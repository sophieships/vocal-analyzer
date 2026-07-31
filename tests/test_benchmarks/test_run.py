from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from benchmarks import history, run
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest


class _FakeResult:
    def __init__(self, label: str) -> None:
        self.label = label

    def to_dict(self) -> dict[str, object]:
        return {
            "audio_info": {
                "duration_seconds": 1.0,
                "file_path": f"/tmp/{self.label}.wav",
                "num_channels": 1,
                "sample_rate": 44_100,
            },
            "formants": {
                "f1_median": 600.0,
                "f2_median": 1500.0,
                "f3_median": 2500.0,
                "f4_median": 3500.0,
                "formant_ceiling_hz": 5250.0,
                "formant_dispersion_hz": 1125.0,
                "vtl_cm": 15.56,
                "available_modes": ["whole_recording"],
                "whole_recording": {
                    "f1_median": 600.0,
                    "f2_median": 1500.0,
                    "f3_median": 2500.0,
                    "f4_median": 3500.0,
                    "formant_ceiling_hz": 5250.0,
                    "formant_dispersion_hz": 1125.0,
                    "vtl_cm": 15.56,
                    "num_voiced_frames": 100,
                },
            },
            "harmonicity": {"mean_hnr_db": 15.0},
            "intensity": {"mean_db": 70.0},
            "pitch": {
                "mean": 120.0,
                "median": 118.0,
                "min": 90.0,
                "max": 180.0,
                "std_dev": 20.0,
                "std_dev_semitones": 3.2,
                "range": 90.0,
                "percentage_voiced": 0.8,
            },
            "voice_quality": {
                "raw_h1_h2_db": 2.5,
                "corrected_h1_h2_db": 2.0,
                "h1_a3_db": 1.2,
                "preferred_metric": "h1_a3",
            },
            "spectral_tilt": 2.5,
            "timestamp": "2026-04-01T00:00:00Z",
        }


def _manifest(entries: tuple[CorpusEntry, ...]) -> SuiteManifest:
    return SuiteManifest(
        name="public-seed",
        version="v1",
        archives={
            "archive": ArchiveSpec(
                key="archive",
                url="https://example.test/archive.zip",
                format="zip",
            )
        },
        entries=entries,
    )


def _entry(entry_id: str) -> CorpusEntry:
    return CorpusEntry(
        entry_id=entry_id,
        dataset="dataset",
        archive_key="archive",
        source_name=f"{entry_id}.wav",
        speaker_id="speaker-1",
        language="en",
        bucket="regression_baseline",
        expected_stressor="none",
    )


def test_classifications_include_new_science_metrics() -> None:
    result = _FakeResult("entry").to_dict()

    classifications = run._classifications(result)

    assert classifications == {
        "pitch": "masculine",
        "formant_dispersion": "androgynous",
    }


def test_classifications_fall_back_to_whole_recording_dispersion() -> None:
    result = _FakeResult("entry").to_dict()
    result["formants"].pop("formant_dispersion_hz")

    classifications = run._classifications(result)

    assert classifications == {
        "pitch": "masculine",
        "formant_dispersion": "androgynous",
    }


def test_classifications_skip_missing_optional_science_metrics() -> None:
    result = _FakeResult("entry").to_dict()
    result["formants"].pop("formant_dispersion_hz")
    result["formants"]["whole_recording"].pop("formant_dispersion_hz")

    classifications = run._classifications(result)

    assert classifications == {"pitch": "masculine"}


def test_source_kind_for_suite_uses_private_for_private_local() -> None:
    assert run._source_kind_for_suite("public-seed") == "public"
    assert run._source_kind_for_suite("sustained-vowel") == "public"
    assert run._source_kind_for_suite("private-local") == "private"


def test_run_controls_preserves_stressor_metadata(monkeypatch) -> None:
    control = next(
        control
        for control in run.DERIVED_CONTROLS
        if control.control_id == "control-mulaw-cmu-slt-a0001"
    )
    captured_metadata: list[dict[str, object]] = []

    def fake_run_targets(targets, *, metadata_for, **_kwargs):
        captured_metadata.append(metadata_for(targets[0]))
        return [], []

    monkeypatch.setattr(run, "DERIVED_CONTROLS", (control,))
    monkeypatch.setattr(run, "generate_selected_controls", lambda _controls: None)
    monkeypatch.setattr(run, "_run_targets", fake_run_targets)

    rows, failures = run._run_controls("all", config=run.BENCHMARK_ANALYSIS_CONFIG)

    assert rows == []
    assert failures == []
    assert captured_metadata[0]["stressor_family"] == "codec_transcode"
    assert captured_metadata[0]["stressor_sweep"] == "mp3-bitrate"
    assert captured_metadata[0]["stressor_severity"] == "severe"
    assert captured_metadata[0]["stressor_parameters"] == {
        "codec": "pcm_mulaw",
        "container": "wav",
    }


def test_run_public_suite_records_failures_without_aborting(
    monkeypatch,
    tmp_path: Path,
    caplog,
) -> None:
    good = _entry("good-entry")
    bad = _entry("bad-entry")
    manifest = _manifest((good, bad))
    run_dir_root = tmp_path / "runs"
    recorded_history: list[dict[str, object]] = []

    monkeypatch.setattr(
        run,
        "manifest_for_subset",
        lambda suite_name, subset: manifest,
    )
    monkeypatch.setattr(run, "DERIVED_CONTROLS", ())
    monkeypatch.setattr(
        run,
        "normalize_manifest",
        lambda _manifest: {
            "good-entry": str(tmp_path / "good.wav"),
            "bad-entry": str(tmp_path / "bad.wav"),
        },
    )
    monkeypatch.setattr(run, "RUNS_DIR", run_dir_root)
    monkeypatch.setattr(
        run,
        "ensure_layout",
        lambda: run_dir_root.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(run, "append_history", recorded_history.append)
    monkeypatch.setattr(run, "now_utc", lambda: datetime(2026, 4, 1, tzinfo=UTC))
    monkeypatch.setattr(
        run,
        "git_metadata",
        lambda: {"sha": "abc", "short_sha": "abc123", "branch": "main", "dirty": False},
    )
    monkeypatch.setattr(
        run,
        "environment_metadata",
        lambda: {
            "machine": "local",
            "python_version": "3.14.0",
            "parselmouth_version": "0.4.7",
        },
    )
    monkeypatch.setattr(run, "build_metric_displays", lambda _result: ["metric"])
    monkeypatch.setattr(run, "generate_summary", lambda _result: "summary")

    def fake_analyze_file(path: Path, config=None) -> _FakeResult:
        assert config is not None
        assert config.optimize_formant_ceiling is False
        assert config.preprocess is False
        if path.name == "bad.wav":
            raise ValueError("bad audio")
        return _FakeResult(path.stem)

    monkeypatch.setattr(run, "analyze_file", fake_analyze_file)

    caplog.set_level("WARNING")
    run_dir = run.run_public_suite()

    results = json.loads((run_dir / "results.json").read_text())
    failures = json.loads((run_dir / "failures.json").read_text())
    summary = (run_dir / "summary.md").read_text()

    assert [row["entry_id"] for row in results] == ["good-entry"]
    assert failures == [
        {
            "analysis_path": str(tmp_path / "bad.wav"),
            "bucket": "regression_baseline",
            "dataset": "dataset",
            "entry_id": "bad-entry",
            "error": "bad audio",
            "error_type": "ValueError",
            "source_kind": "public",
            "speaker_id": "speaker-1",
            "traceback": failures[0]["traceback"],
        }
    ]
    assert "ValueError: bad audio" in failures[0]["traceback"]
    assert "Failed files: 1" in summary
    assert "`bad-entry`" in summary
    assert "Benchmark entry failed: bad-entry" in caplog.text
    assert recorded_history == [
        history.build_history_record(
            mode="run",
            timestamp="2026-04-01T00:00:00+00:00",
            suite="public-seed",
            baseline_version="v1",
            git={"sha": "abc", "short_sha": "abc123", "branch": "main", "dirty": False},
            environment={
                "machine": "local",
                "python_version": "3.14.0",
                "parselmouth_version": "0.4.7",
            },
            pass_count=1,
            warn_count=0,
            fail_count=1,
            artifact_dir=str(run_dir),
        )
    ]


def test_run_suite_tags_private_local_entries_as_private_source(
    monkeypatch,
    tmp_path: Path,
) -> None:
    private_entry = CorpusEntry(
        entry_id="private-entry",
        dataset="private_holdout",
        archive_key="archive",
        source_name="private-entry.wav",
        speaker_id="speaker-1",
        language="en",
        bucket="holdout",
        expected_stressor="none",
    )
    manifest = _manifest((private_entry,))
    run_dir_root = tmp_path / "runs"

    monkeypatch.setattr(run, "manifest_for_subset", lambda suite_name, subset: manifest)
    monkeypatch.setattr(run, "DERIVED_CONTROLS", ())
    monkeypatch.setattr(
        run,
        "normalize_manifest",
        lambda _manifest: {"private-entry": str(tmp_path / "private.wav")},
    )
    monkeypatch.setattr(run, "RUNS_DIR", run_dir_root)
    monkeypatch.setattr(
        run,
        "ensure_layout",
        lambda: run_dir_root.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(run, "append_history", lambda _record: None)
    monkeypatch.setattr(run, "now_utc", lambda: datetime(2026, 4, 1, tzinfo=UTC))
    monkeypatch.setattr(
        run,
        "git_metadata",
        lambda: {"sha": "abc", "short_sha": "abc123", "branch": "main", "dirty": False},
    )
    monkeypatch.setattr(
        run,
        "environment_metadata",
        lambda: {
            "machine": "local",
            "python_version": "3.14.0",
            "parselmouth_version": "0.4.7",
        },
    )
    monkeypatch.setattr(run, "build_metric_displays", lambda _result: ["metric"])
    monkeypatch.setattr(run, "generate_summary", lambda _result: "summary")
    monkeypatch.setattr(
        run,
        "analyze_file",
        lambda _path, config=None: _FakeResult("private"),
    )

    run_dir = run.run_suite("private-local")

    results = json.loads((run_dir / "results.json").read_text())

    assert results[0]["source_kind"] == "private"


def test_run_suite_cleans_up_staging_and_skips_history_on_artifact_failure(
    monkeypatch,
    tmp_path: Path,
) -> None:
    entry = _entry("good-entry")
    manifest = _manifest((entry,))
    run_dir_root = tmp_path / "runs"
    recorded_history: list[dict[str, object]] = []
    real_write_json = run.write_json

    monkeypatch.setattr(run, "manifest_for_subset", lambda suite_name, subset: manifest)
    monkeypatch.setattr(run, "DERIVED_CONTROLS", ())
    monkeypatch.setattr(
        run,
        "normalize_manifest",
        lambda _manifest: {"good-entry": str(tmp_path / "good.wav")},
    )
    monkeypatch.setattr(run, "RUNS_DIR", run_dir_root)
    monkeypatch.setattr(
        run,
        "ensure_layout",
        lambda: run_dir_root.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(run, "append_history", recorded_history.append)
    monkeypatch.setattr(run, "now_utc", lambda: datetime(2026, 4, 1, tzinfo=UTC))
    monkeypatch.setattr(
        run,
        "git_metadata",
        lambda: {"sha": "abc", "short_sha": "abc123", "branch": "main", "dirty": False},
    )
    monkeypatch.setattr(
        run,
        "environment_metadata",
        lambda: {
            "machine": "local",
            "python_version": "3.14.0",
            "parselmouth_version": "0.4.7",
        },
    )
    monkeypatch.setattr(run, "build_metric_displays", lambda _result: ["metric"])
    monkeypatch.setattr(run, "generate_summary", lambda _result: "summary")
    monkeypatch.setattr(
        run,
        "analyze_file",
        lambda _path, config=None: _FakeResult("good"),
    )

    def flaky_write_json(path: Path, payload: object) -> None:
        real_write_json(path, payload)
        if path.name == "comparison.json":
            raise OSError("disk full")

    monkeypatch.setattr(run, "write_json", flaky_write_json)

    with pytest.raises(OSError, match="disk full"):
        run.run_suite("public-seed")

    final_run_dir = run_dir_root / "20260401T000000Z-abc123"
    assert final_run_dir.exists() is False
    assert recorded_history == []
    assert (run_dir_root / ".staging").exists() is False


def test_run_suite_clears_stale_staging_dir_before_reuse(
    monkeypatch,
    tmp_path: Path,
) -> None:
    entry = _entry("good-entry")
    manifest = _manifest((entry,))
    run_dir_root = tmp_path / "runs"
    expected_run_dir = run_dir_root / "20260401T000000Z-abc123"
    stale_staging_dir = run_dir_root / ".staging" / expected_run_dir.name

    monkeypatch.setattr(run, "manifest_for_subset", lambda suite_name, subset: manifest)
    monkeypatch.setattr(run, "DERIVED_CONTROLS", ())
    monkeypatch.setattr(
        run,
        "normalize_manifest",
        lambda _manifest: {"good-entry": str(tmp_path / "good.wav")},
    )
    monkeypatch.setattr(run, "RUNS_DIR", run_dir_root)
    monkeypatch.setattr(
        run,
        "ensure_layout",
        lambda: run_dir_root.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(run, "append_history", lambda _record: None)
    monkeypatch.setattr(run, "now_utc", lambda: datetime(2026, 4, 1, tzinfo=UTC))
    monkeypatch.setattr(
        run,
        "git_metadata",
        lambda: {"sha": "abc", "short_sha": "abc123", "branch": "main", "dirty": False},
    )
    monkeypatch.setattr(
        run,
        "environment_metadata",
        lambda: {
            "machine": "local",
            "python_version": "3.14.0",
            "parselmouth_version": "0.4.7",
        },
    )
    monkeypatch.setattr(run, "build_metric_displays", lambda _result: ["metric"])
    monkeypatch.setattr(run, "generate_summary", lambda _result: "summary")
    monkeypatch.setattr(
        run,
        "analyze_file",
        lambda _path, config=None: _FakeResult("good"),
    )

    stale_staging_dir.mkdir(parents=True, exist_ok=True)
    (stale_staging_dir / "stale.txt").write_text("old run data")

    run_dir = run.run_suite("public-seed")

    assert run_dir == expected_run_dir
    assert (run_dir / "stale.txt").exists() is False
    assert json.loads((run_dir / "results.json").read_text())[0]["entry_id"] == "good-entry"
    assert (run_dir_root / ".staging").exists() is False


def test_analyze_target_propagates_memory_error(
    monkeypatch,
    tmp_path: Path,
) -> None:
    entry = _entry("oom-entry")
    manifest = _manifest((entry,))
    run_dir_root = tmp_path / "runs"

    monkeypatch.setattr(run, "manifest_for_subset", lambda suite_name, subset: manifest)
    monkeypatch.setattr(run, "DERIVED_CONTROLS", ())
    monkeypatch.setattr(
        run,
        "normalize_manifest",
        lambda _manifest: {"oom-entry": str(tmp_path / "oom.wav")},
    )
    monkeypatch.setattr(run, "RUNS_DIR", run_dir_root)
    monkeypatch.setattr(
        run,
        "ensure_layout",
        lambda: run_dir_root.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(run, "append_history", lambda _record: None)
    monkeypatch.setattr(run, "now_utc", lambda: datetime(2026, 4, 1, tzinfo=UTC))
    monkeypatch.setattr(
        run,
        "git_metadata",
        lambda: {"sha": "abc", "short_sha": "abc123", "branch": "main", "dirty": False},
    )
    monkeypatch.setattr(
        run,
        "environment_metadata",
        lambda: {
            "machine": "local",
            "python_version": "3.14.0",
            "parselmouth_version": "0.4.7",
        },
    )
    monkeypatch.setattr(run, "build_metric_displays", lambda _result: ["metric"])
    monkeypatch.setattr(run, "generate_summary", lambda _result: "summary")

    def oom_analyze_file(path, config=None):
        raise MemoryError("out of memory")

    monkeypatch.setattr(run, "analyze_file", oom_analyze_file)

    with pytest.raises(MemoryError, match="out of memory"):
        run.run_suite("public-seed")


def test_run_main_exits_cleanly_for_missing_private_manifest(monkeypatch) -> None:
    monkeypatch.setattr(
        run,
        "_parse_args",
        lambda: SimpleNamespace(suite="private-local", subset="all", corridor="off", json=True),
    )

    def raise_missing_manifest(*_args, **_kwargs):
        raise FileNotFoundError("Private-local benchmark suite is not configured.")

    monkeypatch.setattr(run, "run_suite", raise_missing_manifest)

    with pytest.raises(SystemExit, match="Private-local benchmark suite is not configured"):
        run.main()


def test_run_main_exits_cleanly_for_value_error(monkeypatch) -> None:
    monkeypatch.setattr(
        run,
        "_parse_args",
        lambda: SimpleNamespace(suite="public-seed", subset="all", corridor="off", json=True),
    )
    monkeypatch.setattr(
        run,
        "run_suite",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad subset")),
    )

    with pytest.raises(SystemExit, match="bad subset"):
        run.main()


def test_classifications_returns_empty_for_missing_pitch() -> None:
    result = _FakeResult("entry").to_dict()
    del result["pitch"]
    del result["formants"]

    classifications = run._classifications(result)

    assert classifications == {}


def test_classifications_skips_pitch_when_median_is_none() -> None:
    result = _FakeResult("entry").to_dict()
    result["pitch"]["median"] = None

    classifications = run._classifications(result)

    assert "pitch" not in classifications


def test_classifications_returns_pitch_only_when_formants_missing() -> None:
    result = _FakeResult("entry").to_dict()
    del result["formants"]

    classifications = run._classifications(result)

    assert classifications == {"pitch": "masculine"}


def test_run_main_exits_cleanly_for_runtime_error(monkeypatch) -> None:
    monkeypatch.setattr(
        run,
        "_parse_args",
        lambda: SimpleNamespace(suite="public-seed", subset="all", corridor="off", json=True),
    )
    monkeypatch.setattr(
        run,
        "run_suite",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("network failure")),
    )

    with pytest.raises(SystemExit, match="network failure"):
        run.main()


def test_analysis_config_for_corridor_off_keeps_the_pinned_benchmark_config() -> None:
    config = run.analysis_config_for_corridor("off")

    assert config is run.BENCHMARK_ANALYSIS_CONFIG
    assert config.optimize_formant_ceiling is False
    assert config.preprocess is False


def test_analysis_config_for_corridor_on_overrides_only_the_ceiling_search() -> None:
    off = run.analysis_config_for_corridor("off")
    on = run.analysis_config_for_corridor("on")

    assert on.optimize_formant_ceiling is True
    # Everything else must stay pinned; the leg isolates the ceiling search so a
    # corridor-on/off delta is attributable to the corridor alone.
    assert on.preprocess is False
    assert {
        field: value for field, value in vars(on).items() if field != "optimize_formant_ceiling"
    } == {field: value for field, value in vars(off).items() if field != "optimize_formant_ceiling"}


def test_analysis_config_for_corridor_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError, match="Unsupported corridor mode: sideways"):
        run.analysis_config_for_corridor("sideways")


def _corridor_run(
    monkeypatch,
    tmp_path: Path,
    corridor: str | None,
) -> tuple[Path, list[object], list[dict[str, object]]]:
    """Run a one-entry fake suite in one corridor mode and capture configs and history."""
    manifest = _manifest((_entry("good-entry"),))
    run_dir_root = tmp_path / "runs"
    seen_configs: list[object] = []
    recorded_history: list[dict[str, object]] = []

    monkeypatch.setattr(run, "manifest_for_subset", lambda suite_name, subset: manifest)
    monkeypatch.setattr(run, "DERIVED_CONTROLS", ())
    monkeypatch.setattr(
        run,
        "normalize_manifest",
        lambda _manifest: {"good-entry": str(tmp_path / "good.wav")},
    )
    monkeypatch.setattr(run, "RUNS_DIR", run_dir_root)
    monkeypatch.setattr(
        run,
        "ensure_layout",
        lambda: run_dir_root.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(run, "append_history", recorded_history.append)
    monkeypatch.setattr(run, "now_utc", lambda: datetime(2026, 4, 1, tzinfo=UTC))
    monkeypatch.setattr(
        run,
        "git_metadata",
        lambda: {"sha": "abc", "short_sha": "abc123", "branch": "main", "dirty": False},
    )
    monkeypatch.setattr(
        run,
        "environment_metadata",
        lambda: {
            "machine": "local",
            "python_version": "3.14.0",
            "parselmouth_version": "0.4.7",
        },
    )
    monkeypatch.setattr(run, "build_metric_displays", lambda _result: ["metric"])
    monkeypatch.setattr(run, "generate_summary", lambda _result: "summary")

    def fake_analyze_file(path: Path, config=None) -> _FakeResult:
        seen_configs.append(config)
        return _FakeResult(path.stem)

    monkeypatch.setattr(run, "analyze_file", fake_analyze_file)

    if corridor is None:
        run_dir = run.run_suite("public-seed")
    else:
        run_dir = run.run_suite("public-seed", corridor=corridor)
    return run_dir, seen_configs, recorded_history


def test_run_suite_corridor_on_analyzes_with_the_ceiling_search_enabled(
    monkeypatch,
    tmp_path: Path,
) -> None:
    run_dir, seen_configs, _history = _corridor_run(monkeypatch, tmp_path, "on")

    assert seen_configs
    assert all(config.optimize_formant_ceiling is True for config in seen_configs)
    assert all(config.preprocess is False for config in seen_configs)

    metadata = json.loads((run_dir / "metadata.json").read_text())
    assert metadata["corridor"] == "on"
    assert "Corridor ceiling search: on" in (run_dir / "summary.md").read_text()


def test_run_suite_explicit_corridor_off_keeps_the_pinned_config(
    monkeypatch,
    tmp_path: Path,
) -> None:
    run_dir, seen_configs, _history = _corridor_run(monkeypatch, tmp_path, "off")

    assert seen_configs
    assert all(config.optimize_formant_ceiling is False for config in seen_configs)

    metadata = json.loads((run_dir / "metadata.json").read_text())
    assert metadata["corridor"] == "off"
    assert "Corridor ceiling search: off" in (run_dir / "summary.md").read_text()


def test_run_suite_defaults_to_the_pinned_corridor_off_leg(
    monkeypatch,
    tmp_path: Path,
) -> None:
    # Deliberately omits `corridor=`. Flipping run_suite's default to "on" would
    # silently re-point every registry continuity baseline at the ceiling search,
    # so the default itself has to be pinned, not just the explicit "off" path.
    run_dir, seen_configs, _history = _corridor_run(monkeypatch, tmp_path, None)

    assert seen_configs
    assert all(config.optimize_formant_ceiling is False for config in seen_configs)

    metadata = json.loads((run_dir / "metadata.json").read_text())
    assert metadata["corridor"] == "off"


def test_run_suite_corridor_on_tags_the_history_row(monkeypatch, tmp_path: Path) -> None:
    _run_dir, _configs, recorded = _corridor_run(monkeypatch, tmp_path, "on")

    assert [record["suite"] for record in recorded] == ["public-seed:corridor-on"]


def test_run_suite_corridor_off_leaves_the_history_row_name_unchanged(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _run_dir, _configs, recorded = _corridor_run(monkeypatch, tmp_path, "off")

    assert [record["suite"] for record in recorded] == ["public-seed"]


def test_run_suite_rejects_an_unknown_corridor_mode(monkeypatch, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unsupported corridor mode"):
        _corridor_run(monkeypatch, tmp_path, "maybe")


def test_run_main_forwards_the_parsed_corridor_to_run_suite(monkeypatch, tmp_path: Path) -> None:
    # Without this, deleting `corridor=args.corridor` from main() would leave the
    # flag parsing and appearing in --help while doing nothing at all.
    seen: dict[str, object] = {}

    def fake_run_suite(suite_name, *, subset="all", corridor="off"):
        seen["suite"] = suite_name
        seen["subset"] = subset
        seen["corridor"] = corridor
        return tmp_path / "run"

    monkeypatch.setattr(
        run,
        "_parse_args",
        lambda: SimpleNamespace(suite="sustained-vowel", subset="all", corridor="on", json=False),
    )
    monkeypatch.setattr(run, "run_suite", fake_run_suite)

    run.main()

    assert seen == {"suite": "sustained-vowel", "subset": "all", "corridor": "on"}


def test_run_argparse_defaults_the_corridor_to_off(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["benchmarks.run", "--suite", "sustained-vowel"])

    args = run._parse_args()

    assert args.corridor == "off"


def test_run_argparse_accepts_corridor_on_and_rejects_anything_else(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["benchmarks.run", "--corridor", "on"])
    assert run._parse_args().corridor == "on"

    monkeypatch.setattr("sys.argv", ["benchmarks.run", "--corridor", "sideways"])
    with pytest.raises(SystemExit):
        run._parse_args()
