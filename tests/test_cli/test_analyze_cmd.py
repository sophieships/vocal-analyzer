from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.test_cli.test_display import _make_result as make_analysis_result
from vocal_analyzer.cli import analyze_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.cli.config import UserConfig
from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
)
from vocal_analyzer.storage import jobs as jobs_module
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.jobs import (
    UnsupportedSchemaVersionError as JobSchemaError,
)

runner = CliRunner()


def _stub_analyze_ok(monkeypatch, result=None):
    """Stub analyze_file so the command reaches the post-analysis flow.

    Returns the AnalysisResult the stub yields so tests can assert on it.
    """
    analysis = result if result is not None else make_analysis_result()
    monkeypatch.setattr(
        "vocal_analyzer.engine.analyzer.analyze_file",
        lambda _path, config=None: analysis,
    )
    return analysis


def _redirect_store(tmp_path, monkeypatch) -> JobStore:
    """Point the analyze save path's JobStore at a temp root.

    The save block imports JobStore from vocal_analyzer.storage.jobs at call
    time, so the source symbol is what must be patched.
    """
    store = JobStore(root=tmp_path / "history")
    monkeypatch.setattr(jobs_module, "JobStore", lambda: store)
    return store


def test_top_level_help_uses_descriptive_language() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "Analyze voice recordings for descriptive acoustic tracking." in result.output
    assert "feminization progress" not in result.output


def test_analyze_help_uses_descriptive_language() -> None:
    result = runner.invoke(app, ["analyze", "--help"])

    assert result.exit_code == 0
    assert "Analyze a voice recording and report descriptive acoustic cues." in result.output
    assert "gender perception spectrum" not in result.output


def test_analyze_command_passes_no_preprocess_flag(monkeypatch) -> None:
    captured_config = {}

    def capture_config(_path: Path, config=None):
        captured_config["preprocess"] = config.preprocess
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture_config)

    runner.invoke(app, ["analyze", "test.wav", "--no-preprocess"])
    assert captured_config["preprocess"] is False

    runner.invoke(app, ["analyze", "test.wav"])
    assert captured_config["preprocess"] is True


def test_analyze_command_passes_sibilant_method_flag(monkeypatch) -> None:
    captured_config = {}

    def capture_config(_path: Path, config=None):
        captured_config["sibilant_method"] = config.sibilant_method
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture_config)

    runner.invoke(app, ["analyze", "test.wav", "--sibilant-method", "off"])
    assert captured_config["sibilant_method"] == "off"

    runner.invoke(app, ["analyze", "test.wav"])
    assert captured_config["sibilant_method"] == "energy"


def test_analyze_command_rejects_unknown_sibilant_method() -> None:
    # sibilant_method is Literal-typed, so click rejects the bad value at
    # parse time (exit 2) before the command body runs — no analyze_file stub
    # is needed. This pins the enum-choice contract.
    result = runner.invoke(app, ["analyze", "test.wav", "--sibilant-method", "bogus"])
    assert result.exit_code == 2
    assert "bogus" in result.output


def test_analyze_command_word_gated_transcribes_before_analyze(monkeypatch) -> None:
    from types import SimpleNamespace

    from vocal_analyzer.engine import transcription as transcription_module

    captured: dict = {}

    transcript = SimpleNamespace(
        segments=[SimpleNamespace(text="sass", start=0.0, end=0.3)],
    )

    def fake_transcribe(path, model_name="small", backend="auto"):
        captured["transcribe_called"] = True
        captured["model_name"] = model_name
        captured["backend"] = backend
        return transcript

    def fake_load_audio(_path):
        captured["load_audio_called"] = True
        return object()

    def fake_analyze_sound(_sound, *, config, file_path, transcript_segments=None):
        captured["sibilant_method"] = config.sibilant_method
        captured["segments_text"] = [seg.text for seg in (transcript_segments or [])]
        raise UnusableAudioError("stop early")

    monkeypatch.setattr(transcription_module, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(
        analyze_cmd,
        "load_config",
        lambda: UserConfig(whisper_model="base", whisper_backend="faster-whisper"),
    )
    monkeypatch.setattr("vocal_analyzer.engine.audio.load_audio", fake_load_audio)
    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_sound", fake_analyze_sound)

    runner.invoke(app, ["analyze", "test.wav", "--sibilant-method", "word_gated"])

    assert captured["transcribe_called"] is True
    assert captured["model_name"] == "base"
    assert captured["backend"] == "faster-whisper"
    assert captured["load_audio_called"] is True
    assert captured["sibilant_method"] == "word_gated"
    assert captured["segments_text"] == ["sass"]


def test_analyze_command_word_gated_surfaces_install_hint_when_whisper_missing(
    monkeypatch,
) -> None:
    from vocal_analyzer.engine import transcription as transcription_module
    from vocal_analyzer.engine.transcription import WhisperNotAvailableError

    def raise_missing(path, model_name="small", backend="auto"):
        raise WhisperNotAvailableError("not installed")

    monkeypatch.setattr(transcription_module, "transcribe_audio", raise_missing)

    def should_not_run(*_args, **_kwargs):
        raise AssertionError("analyze_sound must not run when whisper is missing")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_sound", should_not_run)

    result = runner.invoke(
        app,
        ["analyze", "test.wav", "--sibilant-method", "word_gated"],
    )

    assert result.exit_code != 0
    output = result.output.replace("\n", " ")
    # Rich wraps the hint mid-line at narrow widths; match on the
    # distinctive tail so the test is resilient to terminal width.
    assert "--extra transcribe" in output
    # Assert the arm-specific wording so a swap of the two word_gated
    # install-hint blocks (faster-whisper vs transcribe-extra) is caught:
    # this is the WhisperNotAvailableError arm, not the ImportError arm.
    assert "requires faster-whisper" in output


def test_analyze_command_default_speaker_similarity_is_off(monkeypatch) -> None:
    captured = {}

    def capture(_path: Path, config=None):
        captured["method"] = config.speaker_similarity_method
        captured["reference"] = config.speaker_reference_name
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture)

    runner.invoke(app, ["analyze", "test.wav"])

    assert captured["method"] == "off"
    assert captured["reference"] is None


def test_analyze_command_speaker_reference_implies_cosine(monkeypatch) -> None:
    captured = {}

    def capture(_path: Path, config=None):
        captured["method"] = config.speaker_similarity_method
        captured["reference"] = config.speaker_reference_name
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture)

    runner.invoke(
        app,
        ["analyze", "test.wav", "--speaker-reference", "my_target"],
    )

    assert captured["method"] == "cosine"
    assert captured["reference"] == "my_target"


def test_analyze_command_explicit_method_overrides_reference(monkeypatch) -> None:
    # User passes --speaker-reference but forces method off; the
    # explicit override wins.
    captured = {}

    def capture(_path: Path, config=None):
        captured["method"] = config.speaker_similarity_method
        captured["reference"] = config.speaker_reference_name
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture)

    runner.invoke(
        app,
        [
            "analyze",
            "test.wav",
            "--speaker-reference",
            "my_target",
            "--speaker-similarity-method",
            "off",
        ],
    )

    assert captured["method"] == "off"
    assert captured["reference"] == "my_target"


def test_analyze_command_rejects_unknown_speaker_similarity_method() -> None:
    # speaker_similarity_method is Literal-typed, so click rejects the bad
    # value at parse time (exit 2) before the command body runs — no
    # analyze_file stub is needed. This pins the enum-choice contract.
    result = runner.invoke(
        app,
        ["analyze", "test.wav", "--speaker-similarity-method", "maybe"],
    )

    assert result.exit_code == 2
    assert "maybe" in result.output


def test_analyze_command_passes_goal_profile_flag(monkeypatch) -> None:
    captured = {}

    def capture(_path: Path, config=None):
        captured["goal_profile"] = config.goal_profile
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture)

    runner.invoke(app, ["analyze", "test.wav", "--goal-profile", "masculine_reference"])
    assert captured["goal_profile"] == "masculine_reference"


def test_analyze_command_falls_back_to_user_config_goal_profile(monkeypatch) -> None:
    """When --goal-profile is omitted, the persisted UserConfig value wins."""
    from vocal_analyzer.cli.config import UserConfig

    captured = {}

    def capture(_path: Path, config=None):
        captured["goal_profile"] = config.goal_profile
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture)
    monkeypatch.setattr(
        analyze_cmd,
        "load_config",
        lambda: UserConfig(goal_profile="androgynous_reference"),
    )

    runner.invoke(app, ["analyze", "test.wav"])
    assert captured["goal_profile"] == "androgynous_reference"


def test_analyze_command_flag_overrides_persisted_user_config(monkeypatch) -> None:
    """An explicit --goal-profile must beat any persisted UserConfig value.

    Both halves of the resolution chain are covered independently above;
    this pins the chain's actual precedence so a future refactor that
    flips the operator order is caught immediately.
    """
    from vocal_analyzer.cli.config import UserConfig

    captured = {}

    def capture(_path: Path, config=None):
        captured["goal_profile"] = config.goal_profile
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture)
    monkeypatch.setattr(
        analyze_cmd,
        "load_config",
        lambda: UserConfig(goal_profile="masculine_reference"),
    )

    runner.invoke(app, ["analyze", "test.wav", "--goal-profile", "androgynous_reference"])
    assert captured["goal_profile"] == "androgynous_reference"


def _capture_analysis_defaults(monkeypatch, saved: UserConfig) -> dict[str, object]:
    captured: dict[str, object] = {}

    def capture(_path: Path, config=None):
        captured.update(
            pitch_floor=config.pitch_floor,
            pitch_ceiling=config.pitch_ceiling,
            formant_mode=config.formant_mode,
            sibilant_method=config.sibilant_method,
        )
        raise UnusableAudioError("stop early")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", capture)
    monkeypatch.setattr(analyze_cmd, "load_config", lambda: saved)
    return captured


_SAVED_ANALYSIS_DEFAULTS = UserConfig(
    pitch_floor=90.0, pitch_ceiling=450.0, formant_mode="whole", sibilant_method="off"
)


def test_analyze_command_uses_saved_analysis_defaults(monkeypatch) -> None:
    captured = _capture_analysis_defaults(monkeypatch, _SAVED_ANALYSIS_DEFAULTS)

    runner.invoke(app, ["analyze", "test.wav"])

    assert captured == {
        "pitch_floor": 90.0,
        "pitch_ceiling": 450.0,
        "formant_mode": "whole",
        "sibilant_method": "off",
    }


def test_analyze_command_flags_override_saved_analysis_defaults(monkeypatch) -> None:
    captured = _capture_analysis_defaults(monkeypatch, _SAVED_ANALYSIS_DEFAULTS)

    runner.invoke(
        app,
        [
            "analyze",
            "test.wav",
            "--pitch-floor",
            "60",
            "--pitch-ceiling",
            "800",
            "--formant-mode",
            "per_vowel",
            "--sibilant-method",
            "energy",
        ],
    )

    assert captured == {
        "pitch_floor": 60.0,
        "pitch_ceiling": 800.0,
        "formant_mode": "per_vowel",
        "sibilant_method": "energy",
    }


def test_analyze_command_rejects_unknown_goal_profile(monkeypatch) -> None:
    def should_not_be_called(_path: Path, config=None):
        raise AssertionError("analyze_file should not run when validation fails")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", should_not_be_called)

    result = runner.invoke(app, ["analyze", "test.wav", "--goal-profile", "bogus"])
    assert result.exit_code == 1
    assert "Unknown voice goal profile 'bogus'" in result.output


# --- output-format dispatch ------------------------------------------------


def test_analyze_format_json_renders_to_stdout(tmp_path, monkeypatch) -> None:
    """--format json prints the serialized result as JSON to stdout."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)

    result = runner.invoke(app, ["analyze", "test.wav", "--format", "json"])

    assert result.exit_code == 0
    # render_json prints the to_dict() payload; key fields surface as JSON.
    assert '"pitch"' in result.output
    assert '"file_path"' in result.output


def test_analyze_format_md_derives_path_and_writes(tmp_path, monkeypatch) -> None:
    """--format md writes a markdown file at the derived path and reports it."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    audio = tmp_path / "take.wav"
    audio.write_bytes(b"RIFF")

    result = runner.invoke(app, ["analyze", str(audio), "--format", "md"])

    derived = tmp_path / "take_analysis.md"
    assert result.exit_code == 0
    assert derived.exists()
    assert derived.read_text(encoding="utf-8").startswith("# Voice Analysis")
    assert "Analysis saved to:" in result.output.replace("\n", " ")
    assert "take_analysis.md" in result.output.replace("\n", " ")


def test_analyze_format_html_derives_path_and_writes(tmp_path, monkeypatch) -> None:
    """--format html writes an HTML file at the derived path and reports it."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    audio = tmp_path / "take.wav"
    audio.write_bytes(b"RIFF")

    result = runner.invoke(app, ["analyze", str(audio), "--format", "html"])

    derived = tmp_path / "take_analysis.html"
    assert result.exit_code == 0
    assert derived.exists()
    assert "<html" in derived.read_text(encoding="utf-8").lower()
    assert "HTML report saved to:" in result.output.replace("\n", " ")
    assert "take_analysis.html" in result.output.replace("\n", " ")


def test_analyze_saved_path_not_hardwrapped_on_narrow_console(tmp_path, monkeypatch) -> None:
    """The saved-file confirmation keeps the full path on one logical line.

    Regression: Rich hard-wrapped a long path mid-token (e.g.
    ``take_analysis.htm\\nl``), so the post-save assertions failed
    intermittently on CI's deep tmp paths at the default width of 80. A narrow
    console here guarantees the path *would* wrap without ``soft_wrap=True``, so
    asserting the whole path is one contiguous run locks the fix in place.
    """
    from rich.console import Console

    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(analyze_cmd, "console", Console(width=40))
    audio = tmp_path / "take.wav"
    audio.write_bytes(b"RIFF")

    result = runner.invoke(app, ["analyze", str(audio), "--format", "html"])

    assert result.exit_code == 0
    derived = tmp_path / "take_analysis.html"
    # Full path present as one contiguous substring — no newline split anywhere
    # in it. This fails if Rich hard-wraps the path at width 40.
    assert str(derived) in result.output


def test_analyze_format_md_honors_explicit_output(tmp_path, monkeypatch) -> None:
    """--output overrides the derived path for md format."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    audio = tmp_path / "take.wav"
    audio.write_bytes(b"RIFF")
    out_path = tmp_path / "custom" / "report.md"
    out_path.parent.mkdir()

    result = runner.invoke(
        app, ["analyze", str(audio), "--format", "md", "--output", str(out_path)]
    )

    assert result.exit_code == 0
    assert out_path.exists()
    assert not (tmp_path / "take_analysis.md").exists()


def test_analyze_format_terminal_is_default(tmp_path, monkeypatch) -> None:
    """The default (rich) path renders the analysis panel to the terminal."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)

    result = runner.invoke(app, ["analyze", "test.wav"])

    assert result.exit_code == 0
    assert "Voice Analysis Results" in result.output


# --- --output guard and audio-error exits ----------------------------------


def test_analyze_output_rejected_without_md_or_html(monkeypatch) -> None:
    """--output is only valid with --format md or html; otherwise exit 1."""

    def should_not_run(_path, config=None):
        raise AssertionError("analyze_file must not run when --output is rejected")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", should_not_run)

    result = runner.invoke(app, ["analyze", "test.wav", "--output", "out.md", "--format", "json"])

    assert result.exit_code == 1
    assert "--output is only supported with --format md or html" in result.output


def test_analyze_output_allowed_with_md(tmp_path, monkeypatch) -> None:
    """The guard permits --output when --format is md (no early exit)."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    out_path = tmp_path / "report.md"

    result = runner.invoke(
        app, ["analyze", "test.wav", "--output", str(out_path), "--format", "md"]
    )

    assert result.exit_code == 0
    assert out_path.exists()


def test_analyze_audio_load_error_exits_cleanly(monkeypatch) -> None:
    """AudioLoadError surfaces its message and exits 1 with no traceback."""

    def raise_load_error(_path, config=None):
        raise AudioLoadError("Could not read codec.")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", raise_load_error)

    result = runner.invoke(app, ["analyze", "bad.wav"])

    assert result.exit_code == 1
    assert "Could not read codec." in result.output
    assert "Traceback" not in result.output


def test_analyze_audio_too_short_error_exits_cleanly(monkeypatch) -> None:
    """AudioTooShortError surfaces its message and exits 1."""

    def raise_too_short(_path, config=None):
        raise AudioTooShortError("Recording is too short to analyze.")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", raise_too_short)

    result = runner.invoke(app, ["analyze", "short.wav"])

    assert result.exit_code == 1
    assert "Recording is too short to analyze." in result.output
    assert "Traceback" not in result.output


def test_analyze_unusable_audio_error_exits_cleanly(monkeypatch) -> None:
    """UnusableAudioError surfaces its message and exits 1."""

    def raise_unusable(_path, config=None):
        raise UnusableAudioError("Recording contains no voiced audio.")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", raise_unusable)

    result = runner.invoke(app, ["analyze", "silent.wav"])

    assert result.exit_code == 1
    assert "Recording contains no voiced audio." in result.output
    assert "Traceback" not in result.output


# --- history save / --no-save / save-failure -------------------------------


def test_analyze_saves_session_by_default(tmp_path, monkeypatch) -> None:
    """A successful analysis persists a done job and prints the saved id."""
    _stub_analyze_ok(monkeypatch)
    store = _redirect_store(tmp_path, monkeypatch)

    audio = tmp_path / "test.wav"
    audio.write_bytes(b"recording")
    result = runner.invoke(app, ["analyze", str(audio), "--label", "week 3"])

    assert result.exit_code == 0
    assert "Session saved" in result.output

    jobs, _ = store.list(kind="analyze", status="done", label_set=True, limit=10)
    assert len(jobs) == 1
    saved = jobs[0]
    assert saved.label == "week 3"
    assert Path(saved.audio_path).read_bytes() == b"recording"
    assert Path(saved.audio_path) != audio
    audio.unlink()
    assert Path(saved.audio_path).exists()
    assert saved.status == "done"
    # The persisted result round-trips to the analysis we stubbed in.
    assert saved.result is not None
    assert "analysis" in saved.result
    # The printed id prefix matches the persisted job.
    assert saved.id[:8] in result.output


def test_analyze_label_defaults_to_filename(tmp_path, monkeypatch) -> None:
    """Without --label, the saved session is labelled with the filename."""
    _stub_analyze_ok(monkeypatch)
    store = _redirect_store(tmp_path, monkeypatch)

    result = runner.invoke(app, ["analyze", "test.wav", "--no-save-audio"])

    assert result.exit_code == 0
    jobs, _ = store.list(kind="analyze", status="done", label_set=True, limit=10)
    assert len(jobs) == 1
    # result.audio_info.file_path is /tmp/test.wav -> filename test.wav.
    assert jobs[0].label == "test.wav"
    assert jobs[0].filename == "test.wav"
    assert jobs[0].audio_path is None


def test_analyze_no_save_skips_history(tmp_path, monkeypatch) -> None:
    """--no-save skips the save block entirely: nothing persisted, no message."""
    _stub_analyze_ok(monkeypatch)
    store = _redirect_store(tmp_path, monkeypatch)

    # If the save block ran it would call create(); make that fail loudly so a
    # regression that ignores --no-save is caught here too.
    def fail_create(_job):
        raise AssertionError("create must not run when --no-save is passed")

    monkeypatch.setattr(store, "create", fail_create)

    result = runner.invoke(app, ["analyze", "test.wav", "--no-save"])

    assert result.exit_code == 0
    assert "Session saved" not in result.output
    jobs, _ = store.list(kind="analyze", status="done", label_set=True, limit=10)
    assert jobs == []


@pytest.mark.parametrize(
    "exc",
    [
        OSError("disk full"),
        json.JSONDecodeError("bad json", doc="", pos=0),
        sqlite3.DatabaseError("db locked"),
        JobSchemaError(found="9", expected="2"),
    ],
)
def test_analyze_save_failure_warns_without_crashing(tmp_path, monkeypatch, exc) -> None:
    """Each caught store error is reported as a warning, not a crash.

    The save block catches (OSError, json.JSONDecodeError,
    sqlite3.DatabaseError, JobSchemaError). All four must be swallowed into
    a warning so a failed save never fails an otherwise-successful analysis.
    """
    _stub_analyze_ok(monkeypatch)
    store = _redirect_store(tmp_path, monkeypatch)

    def raise_exc(_job):
        raise exc

    monkeypatch.setattr(store, "create", raise_exc)

    result = runner.invoke(app, ["analyze", "test.wav"])

    # The analysis itself succeeded; the save failure must not fail the command.
    assert result.exit_code == 0
    output = result.output.replace("\n", " ")
    assert "Warning:" in output
    assert "Failed to save session" in output


def test_analyze_save_unexpected_error_is_not_swallowed(tmp_path, monkeypatch) -> None:
    """An exception outside the caught set must NOT be swallowed.

    Pins the boundary so a regression that broadens the catch to bare
    ``except Exception`` (hiding real bugs) is caught: a ValueError from the
    store should propagate and fail the command, not warn-and-continue.
    """
    _stub_analyze_ok(monkeypatch)
    store = _redirect_store(tmp_path, monkeypatch)

    def raise_value_error(_job):
        raise ValueError("unexpected bug")

    monkeypatch.setattr(store, "create", raise_value_error)

    result = runner.invoke(app, ["analyze", "test.wav"])

    assert result.exit_code != 0
    assert "Failed to save session" not in result.output


# --- word_gated install-hint exits -----------------------------------------


def test_analyze_word_gated_missing_transcribe_extra_exits(monkeypatch) -> None:
    """When the transcription module can't be imported, exit 1 with install hint.

    Setting the module to None in sys.modules makes ``from
    vocal_analyzer.engine.transcription import ...`` raise ImportError,
    exercising the ImportError arm distinct from WhisperNotAvailableError.
    """
    import sys

    def should_not_run(*_args, **_kwargs):
        raise AssertionError("analysis must not run when the transcribe extra is missing")

    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_sound", should_not_run)
    monkeypatch.setattr("vocal_analyzer.engine.analyzer.analyze_file", should_not_run)
    monkeypatch.setitem(sys.modules, "vocal_analyzer.engine.transcription", None)

    result = runner.invoke(app, ["analyze", "test.wav", "--sibilant-method", "word_gated"])

    assert result.exit_code == 1
    output = result.output.replace("\n", " ")
    assert "requires the transcribe extra" in output
    assert "--extra transcribe" in output



def test_analyze_word_gated_saved_default_names_its_source(monkeypatch) -> None:
    """A word_gated default from config.toml says so, since no flag was passed."""
    import sys

    monkeypatch.setattr(
        analyze_cmd, "load_config", lambda: UserConfig(sibilant_method="word_gated")
    )
    monkeypatch.setitem(sys.modules, "vocal_analyzer.engine.transcription", None)

    result = runner.invoke(app, ["analyze", "test.wav"])

    assert result.exit_code == 1
    output = result.output.replace("\n", " ")
    assert "The saved sibilant_method default (word_gated) requires" in output

# --- show_classification threading (GitHub #309) ----------------------------


def _md_metrics_rows(md_text: str) -> list[str]:
    """Return the pipe-delimited data rows of the '## Metrics' table."""
    lines = md_text.splitlines()
    start = lines.index("## Metrics")
    rows: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if line.startswith("|") and "----" not in line and "Classification" not in line:
            rows.append(line)
    return rows


def test_analyze_markdown_shows_classification_when_enabled(tmp_path, monkeypatch) -> None:
    """With show_classification on, the Metrics table carries band labels."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(analyze_cmd, "load_config", lambda: UserConfig(show_classification=True))
    out_path = tmp_path / "report.md"

    result = runner.invoke(
        app, ["analyze", "test.wav", "--format", "md", "--output", str(out_path), "--no-save"]
    )

    assert result.exit_code == 0, result.output
    rows = _md_metrics_rows(out_path.read_text(encoding="utf-8"))
    assert rows, "expected classified metric rows when classification is on"
    assert any(
        band in row for row in rows for band in ("Masculine", "Androgynous", "Feminine")
    )


def test_analyze_markdown_hides_classification_when_disabled(tmp_path, monkeypatch) -> None:
    """With show_classification off, values remain but band labels are dropped."""
    _stub_analyze_ok(monkeypatch)
    _redirect_store(tmp_path, monkeypatch)
    monkeypatch.setattr(analyze_cmd, "load_config", lambda: UserConfig(show_classification=False))
    out_path = tmp_path / "report.md"

    result = runner.invoke(
        app, ["analyze", "test.wav", "--format", "md", "--output", str(out_path), "--no-save"]
    )

    assert result.exit_code == 0, result.output
    md_text = out_path.read_text(encoding="utf-8")
    # The classified-metrics section is omitted entirely — no dangling header,
    # no classification column. (The Goal line still names the target profile,
    # which is target language, not a classification of the speaker.)
    assert "## Metrics" not in md_text
    assert "Classification" not in md_text
    # Metric values are still reported in the detailed sections.
    assert "170.0 Hz" in md_text


@pytest.mark.parametrize(
    "options, message",
    [
        (["--pitch-floor", "0"], "pitch_floor"),
        (["--pitch-floor", "601"], "pitch_floor"),
        (["--pitch-ceiling", "1300"], "pitch_ceiling"),
        (["--pitch-floor", "300", "--pitch-ceiling", "200"], "greater than"),
        (["--speaker-reference", "!!!"], "speaker_reference_name"),
    ],
)
def test_invalid_analysis_config_exits_cleanly(options, message):
    result = runner.invoke(app, ["analyze", "unused.wav", "--no-save", *options])
    assert result.exit_code == 1
    assert message in result.output
    assert isinstance(result.exception, SystemExit)
    assert "Traceback" not in result.output


def test_analyze_transcription_failure_exits_cleanly(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("decoder failed")

    monkeypatch.setattr("vocal_analyzer.engine.transcription.transcribe_audio", fail)
    result = runner.invoke(app, ["analyze", "unused.wav", "--sibilant-method", "word_gated"])
    assert result.exit_code == 1
    assert "decoder failed" in result.output
    assert isinstance(result.exception, SystemExit)


def test_audio_copy_failure_removes_history_job(tmp_path, monkeypatch):
    _stub_analyze_ok(monkeypatch)
    store = _redirect_store(tmp_path, monkeypatch)
    result = runner.invoke(app, ["analyze", str(tmp_path / "missing.wav")])
    assert result.exit_code == 0
    assert "Failed to save session" in result.output
    assert store.list(limit=10)[0] == []
