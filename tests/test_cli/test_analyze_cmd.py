from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from vocal_analyzer.cli import analyze_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.cli.config import UserConfig
from vocal_analyzer.engine.audio import UnusableAudioError

runner = CliRunner()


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

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture_config)

    runner.invoke(app, ["analyze", "test.wav", "--no-preprocess"])
    assert captured_config["preprocess"] is False

    runner.invoke(app, ["analyze", "test.wav"])
    assert captured_config["preprocess"] is True


def test_analyze_command_passes_sibilant_method_flag(monkeypatch) -> None:
    captured_config = {}

    def capture_config(_path: Path, config=None):
        captured_config["sibilant_method"] = config.sibilant_method
        raise UnusableAudioError("stop early")

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture_config)

    runner.invoke(app, ["analyze", "test.wav", "--sibilant-method", "off"])
    assert captured_config["sibilant_method"] == "off"

    runner.invoke(app, ["analyze", "test.wav"])
    assert captured_config["sibilant_method"] == "energy"


def test_analyze_command_rejects_unknown_sibilant_method(monkeypatch) -> None:
    def should_not_be_called(_path: Path, config=None):
        raise AssertionError("analyze_file should not run when validation fails")

    monkeypatch.setattr(analyze_cmd, "analyze_file", should_not_be_called)

    result = runner.invoke(app, ["analyze", "test.wav", "--sibilant-method", "bogus"])
    assert result.exit_code != 0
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
    monkeypatch.setattr(analyze_cmd, "load_audio", fake_load_audio)
    monkeypatch.setattr(analyze_cmd, "analyze_sound", fake_analyze_sound)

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

    monkeypatch.setattr(analyze_cmd, "analyze_sound", should_not_run)

    result = runner.invoke(
        app, ["analyze", "test.wav", "--sibilant-method", "word_gated"],
    )

    assert result.exit_code != 0
    # Rich wraps the hint mid-line at narrow widths; match on the
    # distinctive tail so the test is resilient to terminal width.
    assert "--extra transcribe" in result.output.replace("\n", " ")


def test_analyze_command_default_speaker_similarity_is_off(monkeypatch) -> None:
    captured = {}

    def capture(_path: Path, config=None):
        captured["method"] = config.speaker_similarity_method
        captured["reference"] = config.speaker_reference_name
        raise UnusableAudioError("stop early")

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture)

    runner.invoke(app, ["analyze", "test.wav"])

    assert captured["method"] == "off"
    assert captured["reference"] is None


def test_analyze_command_speaker_reference_implies_cosine(monkeypatch) -> None:
    captured = {}

    def capture(_path: Path, config=None):
        captured["method"] = config.speaker_similarity_method
        captured["reference"] = config.speaker_reference_name
        raise UnusableAudioError("stop early")

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture)

    runner.invoke(
        app, ["analyze", "test.wav", "--speaker-reference", "my_target"],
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

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture)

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


def test_analyze_command_rejects_unknown_speaker_similarity_method(
    monkeypatch,
) -> None:
    def should_not_be_called(_path: Path, config=None):
        raise AssertionError("analyze_file should not run when validation fails")

    monkeypatch.setattr(analyze_cmd, "analyze_file", should_not_be_called)

    result = runner.invoke(
        app,
        ["analyze", "test.wav", "--speaker-similarity-method", "maybe"],
    )

    assert result.exit_code != 0
    assert "maybe" in result.output


def test_analyze_command_handles_unusable_audio_cleanly(monkeypatch) -> None:
    def raise_unusable(_path: Path, config=None):
        raise UnusableAudioError("Recording contains no voiced audio and cannot be analyzed.")

    monkeypatch.setattr(analyze_cmd, "analyze_file", raise_unusable)

    result = runner.invoke(app, ["analyze", "bad.wav"])

    assert result.exit_code == 1
    assert "Recording contains no voiced audio and cannot be analyzed." in result.output
    assert "Traceback" not in result.output


def test_analyze_command_passes_goal_profile_flag(monkeypatch) -> None:
    captured = {}

    def capture(_path: Path, config=None):
        captured["goal_profile"] = config.goal_profile
        raise UnusableAudioError("stop early")

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture)

    runner.invoke(app, ["analyze", "test.wav", "--goal-profile", "masculine_reference"])
    assert captured["goal_profile"] == "masculine_reference"


def test_analyze_command_falls_back_to_user_config_goal_profile(monkeypatch) -> None:
    """When --goal-profile is omitted, the persisted UserConfig value wins."""
    from vocal_analyzer.cli.config import UserConfig

    captured = {}

    def capture(_path: Path, config=None):
        captured["goal_profile"] = config.goal_profile
        raise UnusableAudioError("stop early")

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture)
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

    monkeypatch.setattr(analyze_cmd, "analyze_file", capture)
    monkeypatch.setattr(
        analyze_cmd,
        "load_config",
        lambda: UserConfig(goal_profile="masculine_reference"),
    )

    runner.invoke(
        app, ["analyze", "test.wav", "--goal-profile", "androgynous_reference"]
    )
    assert captured["goal_profile"] == "androgynous_reference"


def test_analyze_command_rejects_unknown_goal_profile(monkeypatch) -> None:
    def should_not_be_called(_path: Path, config=None):
        raise AssertionError("analyze_file should not run when validation fails")

    monkeypatch.setattr(analyze_cmd, "analyze_file", should_not_be_called)

    result = runner.invoke(app, ["analyze", "test.wav", "--goal-profile", "bogus"])
    assert result.exit_code == 1
    assert "Unknown voice goal profile 'bogus'" in result.output
