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
                "available_modes": ["whole_recording"],
            },
            "harmonicity": {"mean_hnr_db": 15.0},
            "pitch": {
                "mean": 120.0,
                "median": 118.0,
                "min": 90.0,
                "max": 180.0,
                "std_dev": 20.0,
                "range": 90.0,
                "percentage_voiced": 0.8,
            },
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


def test_classifications_skip_incomplete_per_vowel_payload() -> None:
    result = _FakeResult("entry").to_dict()
    result["formants"]["per_vowel"] = {}

    classifications = run._classifications(result)

    assert "f2_per_vowel" not in classifications


def test_classifications_skip_missing_per_vowel_f3() -> None:
    result = _FakeResult("entry").to_dict()
    result["formants"]["per_vowel"] = {
        "aggregate": {
            "f1_median": 600.0,
            "f2_median": 1500.0,
            "f3_median": None,
        }
    }

    classifications = run._classifications(result)

    assert "f1_per_vowel" in classifications
    assert "f2_per_vowel" in classifications
    assert "f3_per_vowel" not in classifications


def test_manifest_for_run_smoke_filters_public_manifest(monkeypatch) -> None:
    manifest = _manifest(
        (
            _entry("cmu-bdl-a0001"),
            _entry("ravdess-actor01-neutral"),
            _entry("skip-entry"),
        )
    )
    monkeypatch.setattr(run, "PUBLIC_SEED_MANIFEST", manifest)

    smoke_manifest = run._manifest_for_run("public-seed", "smoke")

    assert [entry.entry_id for entry in smoke_manifest.entries] == [
        "cmu-bdl-a0001",
        "ravdess-actor01-neutral",
    ]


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

    monkeypatch.setattr(run, "PUBLIC_SEED_MANIFEST", manifest)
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
    monkeypatch.setattr(run, "interpret_result", lambda _result: ["insight"])
    monkeypatch.setattr(run, "generate_summary", lambda _result, _insights: "summary")

    def fake_analyze_file(path: Path) -> _FakeResult:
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


def test_run_main_exits_cleanly_for_missing_private_manifest(monkeypatch) -> None:
    monkeypatch.setattr(
        run,
        "_parse_args",
        lambda: SimpleNamespace(suite="private-local", subset="all", json=True),
    )

    def raise_missing_manifest(*_args, **_kwargs):
        raise FileNotFoundError("Private-local benchmark suite is not configured.")

    monkeypatch.setattr(run, "run_suite", raise_missing_manifest)

    with pytest.raises(SystemExit, match="Private-local benchmark suite is not configured"):
        run.main()
