"""Shared benchmark dashboard artifacts and temporary tree fixture."""

import json
from pathlib import Path

import pytest

from vocal_analyzer.benchmark_reader import history, perf_history

SAMPLE_HISTORY = [
    {
        "mode": "run",
        "timestamp": "2026-04-07T00:42:56.135076+00:00",
        "suite": "public_seed",
        "baseline_version": "v1",
        "branch": "main",
        "short_sha": "cb5372d",
        "dirty": False,
        "machine": "mac.lan",
        "python_version": "3.14.2",
        "parselmouth_version": "0.4.7",
        "pass_count": 58,
        "warn_count": 0,
        "fail_count": 0,
        "artifact_dir": "/abs/path/runs/20260407T004256Z-cb5372d",
    },
    {
        "mode": "run",
        "timestamp": "2026-04-11T03:07:47.232146+00:00",
        "suite": "sustained-vowel",
        "baseline_version": "v1",
        "branch": "feat/cpps",
        "short_sha": "52be6b9",
        "dirty": True,
        "machine": "mac.lan",
        "python_version": "3.14.2",
        "parselmouth_version": "0.4.7",
        "pass_count": 10,
        "warn_count": 1,
        "fail_count": 0,
        "artifact_dir": "/tmp/benchmark-run",
    },
]

SAMPLE_PERF_HISTORY = [
    {
        "timestamp": "20260402T022159Z",
        "branch": "feat/perf",
        "short_sha": "64b1b25",
        "dirty": False,
        "machine": "mac.lan",
        "both_median_ms": 18432.0,
        "whole_median_ms": 12922.7,
        "peak_rss_mb": 1595.1,
        "fixture_duration_s": 329.0,
        "scaling_linear": True,
        "artifact_dir": "/abs/path/perf/runs/20260402T022159Z-64b1b25",
    },
]

SAMPLE_METADATA = {
    "timestamp": "2026-04-07T00:42:56.135076+00:00",
    "suite": "public-seed",
    "subset": "all",
    "baseline_version": "v1",
    "git": {"sha": "abc", "short_sha": "cb5372d", "branch": "main", "dirty": False},
    "environment": {
        "machine": "mac.lan",
        "platform": "darwin",
        "python_version": "3.14.2",
        "parselmouth_version": "0.4.7",
    },
    "artifact_dir": "/abs/path",
}

SAMPLE_RESULTS = [
    {
        "entry_id": "cmu-bdl-a0001",
        "dataset": "cmu-arctic",
        "bucket": "regression_baseline",
        "speaker_id": "bdl",
        "source_kind": "public",
        "analysis_path": "<normalized>",
        "analysis_modes": ["whole_recording"],
        "metadata": {},
        "result": {
            "audio_info": {"duration_seconds": 3.5, "sample_rate": 44100},
            "pitch": {
                "mean": 120.5,
                "median": 118.2,
                "min": 85.0,
                "max": 200.0,
                "std_dev": 15.3,
                "range": 115.0,
                "percentage_voiced": 0.72,
            },
            "formants": {
                "f1_median": 450.0,
                "f2_median": 1500.0,
                "f3_median": 2500.0,
                "f4_median": 3500.0,
                "formant_ceiling_hz": 5500.0,
                "formant_dispersion_hz": 1050.0,
                "vtl_cm": 16.2,
                "whole_recording": {},
                "per_vowel": {
                    "aggregate": {"f1_median": 440.0, "f2_median": 1480.0, "f3_median": 2490.0}
                },
            },
            "harmonicity": {"mean_hnr_db": 12.5},
            "intensity": {"mean_db": 65.0},
            "timestamp": "2026-04-07T00:42:56Z",
        },
        "classifications": {"pitch": "masculine", "formant_dispersion": "masculine"},
        "summary": "Pitch 120.5 Hz (masculine)",
        "insight_count": 12,
    },
]

SAMPLE_COMPARISON = {
    "baseline_name": "public-seed-v13",
    "run_dir": "/abs/path",
    "total_files": 58,
    "failures": [],
    "warnings": [],
    "passed": True,
    "summary": {"failure_count": 0, "warning_count": 0},
}

RUN_ID = "20260407T004256Z-cb5372d"
RUN_ID_2 = "20260408T120000Z-aaa1111"

SAMPLE_RESULTS_2 = [
    {
        "entry_id": "cmu-bdl-a0001",
        "dataset": "cmu-arctic",
        "bucket": "regression_baseline",
        "speaker_id": "bdl",
        "source_kind": "public",
        "analysis_path": "<normalized>",
        "analysis_modes": ["whole_recording"],
        "metadata": {},
        "result": {
            "audio_info": {"duration_seconds": 3.5, "sample_rate": 44100},
            "pitch": {
                "mean": 121.0,
                "median": 119.0,
                "min": 86.0,
                "max": 201.0,
                "std_dev": 15.5,
                "range": 115.0,
                "percentage_voiced": 0.73,
            },
            "formants": {
                "f1_median": 451.0,
                "f2_median": 1501.0,
                "f3_median": 2501.0,
                "f4_median": 3501.0,
                "formant_ceiling_hz": 5500.0,
                "formant_dispersion_hz": 1051.0,
                "vtl_cm": 16.3,
                "whole_recording": {},
                "per_vowel": {
                    "aggregate": {"f1_median": 441.0, "f2_median": 1481.0, "f3_median": 2491.0}
                },
            },
            "harmonicity": {"mean_hnr_db": 12.6},
            "intensity": {"mean_db": 65.1},
            "timestamp": "2026-04-08T12:00:00Z",
        },
        "classifications": {"pitch": "masculine", "formant_dispersion": "masculine"},
        "summary": "Pitch 121.0 Hz (masculine)",
        "insight_count": 12,
    },
    {
        "entry_id": "new-entry-only-in-run2",
        "dataset": "cmu-arctic",
        "bucket": "regression_baseline",
        "speaker_id": "bdl",
        "source_kind": "public",
        "analysis_path": "<normalized>",
        "analysis_modes": ["whole_recording"],
        "metadata": {},
        "result": {
            "audio_info": {"duration_seconds": 2.0, "sample_rate": 44100},
            "pitch": {
                "mean": 130.0,
                "median": 128.0,
                "min": 90.0,
                "max": 170.0,
                "std_dev": 10.0,
                "range": 80.0,
                "percentage_voiced": 0.8,
            },
            "formants": {
                "f1_median": 400.0,
                "f2_median": 1400.0,
                "f3_median": 2400.0,
                "f4_median": 3400.0,
                "formant_ceiling_hz": 5500.0,
                "formant_dispersion_hz": 1000.0,
                "vtl_cm": 17.0,
                "whole_recording": {},
                "per_vowel": {
                    "aggregate": {"f1_median": 400.0, "f2_median": 1400.0, "f3_median": 2400.0}
                },
            },
            "harmonicity": {"mean_hnr_db": 11.0},
            "intensity": {"mean_db": 60.0},
            "timestamp": "2026-04-08T12:00:00Z",
        },
        "classifications": {"pitch": "masculine", "formant_dispersion": "masculine"},
        "summary": "Pitch 130.0 Hz (masculine)",
        "insight_count": 10,
    },
]


@pytest.fixture()
def benchmark_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a temporary benchmark artifact tree and patch paths."""
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    history_file = history_dir / "history.jsonl"
    history_file.write_text("\n".join(json.dumps(r) for r in SAMPLE_HISTORY) + "\n")

    perf_dir = tmp_path / "perf"
    perf_dir.mkdir()
    perf_history_file = perf_dir / "history.jsonl"
    perf_history_file.write_text("\n".join(json.dumps(r) for r in SAMPLE_PERF_HISTORY) + "\n")
    perf_runs = perf_dir / "runs"
    perf_runs.mkdir()
    perf_run = perf_runs / "20260402T022159Z-64b1b25"
    perf_run.mkdir()
    (perf_run / "results.json").write_text(json.dumps({"analysis": {}, "memory": {}}))

    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    run = runs_dir / RUN_ID
    run.mkdir()
    (run / "metadata.json").write_text(json.dumps(SAMPLE_METADATA))
    (run / "results.json").write_text(json.dumps(SAMPLE_RESULTS))
    (run / "failures.json").write_text(json.dumps([]))
    (run / "comparison.json").write_text(json.dumps(SAMPLE_COMPARISON))

    run2 = runs_dir / RUN_ID_2
    run2.mkdir()
    (run2 / "metadata.json").write_text(
        json.dumps(
            {
                **SAMPLE_METADATA,
                "timestamp": "2026-04-08T12:00:00+00:00",
                "git": {"sha": "aaa", "short_sha": "aaa1111", "branch": "main", "dirty": False},
            }
        )
    )
    (run2 / "results.json").write_text(json.dumps(SAMPLE_RESULTS_2))

    monkeypatch.setattr(history, "HISTORY_FILE", history_file)
    monkeypatch.setattr(perf_history, "PERF_HISTORY_FILE", perf_history_file)
    monkeypatch.setattr("vocal_analyzer.web.benchmark_api.RUNS_DIR", runs_dir)
    monkeypatch.setattr("vocal_analyzer.web.benchmark_api.PERF_RUNS_DIR", perf_runs)

    return tmp_path
