"""Blessing a run as a baseline scrubs local paths and the machine name."""

from __future__ import annotations

import json
from pathlib import Path

from benchmarks import compare
from tests.helpers.benchmark_rows import benchmark_row, write_json
from vocal_analyzer.benchmark_reader import baselines
from vocal_analyzer.benchmark_reader.compare import compare_to_baseline


def test_bless_run_sanitizes_paths_and_remains_comparable(
    tmp_path: Path,
    monkeypatch,
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write_json(
        run_dir / "metadata.json",
        {
            "artifact_dir": "/Users/dev/repos/vocal-analyzer/benchmarks/.artifacts/runs/example",
            "suite": "public-seed",
            "timestamp": "2026-03-30T23:10:25.817812+00:00",
            "git": {
                "branch": "feat",
                "dirty": False,
                "sha": "a" * 40,
                "short_sha": "abc1234",
            },
            "environment": {
                "machine": "mac.lan",
                "python_version": "3.14.2",
                "parselmouth_version": "0.4.7",
            },
        },
    )
    write_json(
        run_dir / "results.json",
        [
            benchmark_row(
                "entry-1",
                analysis_path="/Users/dev/repos/vocal-analyzer/benchmarks/.cache/normalized/entry-1.wav",
                audio_path="/Users/dev/repos/vocal-analyzer/benchmarks/.cache/normalized/entry-1.wav",
                tags=("baseline",),
            )
        ],
    )
    leaked_path = "/Users/dev/repos/vocal-analyzer/benchmarks/.artifacts/runs/example"
    (run_dir / "summary.md").write_text(
        f"# summary\n- Machine: mac.lan\n- Run directory: {leaked_path}\n"
    )
    write_json(
        run_dir / "comparison.json",
        {
            "baseline_name": "public-seed-v0",
            "run_dir": leaked_path,
            "passed": True,
            "failures": [],
            "warnings": [],
            "summary": {"failure_count": 0, "warning_count": 0},
            "total_files": 1,
        },
    )
    write_json(
        run_dir / "validation-report.json",
        {
            "schema_version": "validation-report-v2",
            "run_dir": leaked_path,
            "run_metadata": {
                "suite": "public-seed",
                "artifact_dir": leaked_path,
                "environment": {"machine": "mac.lan", "platform": "macOS"},
            },
        },
    )
    (run_dir / "validation-report.md").write_text(
        f"# Validation Report\n- Run directory: `{leaked_path}`\n- Machine: mac.lan\n"
    )

    monkeypatch.setattr(baselines, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    destination = compare.bless_run(run_dir, "public-seed-v1")

    metadata = json.loads((destination / "metadata.json").read_text())
    results = json.loads((destination / "results.json").read_text())
    assert metadata["artifact_dir"] == "<artifact-dir>"
    assert metadata["environment"]["machine"] == "<machine>"
    assert results[0]["analysis_path"] == "<normalized>"
    assert results[0]["result"]["audio_info"]["file_path"] == "<audio-path>"
    assert results[0]["result"]["timestamp"] == "<timestamp>"

    # Review artifacts must be scrubbed of local paths and host identifiers
    # because the blessed bundle is committed and redistributed in the wheel.
    report = json.loads((destination / "validation-report.json").read_text())
    assert report["run_metadata"]["artifact_dir"] == "<artifact-dir>"
    assert report["run_metadata"]["environment"]["machine"] == "<machine>"
    assert not Path(report["run_dir"]).is_absolute()
    blessed_comparison = json.loads((destination / "comparison.json").read_text())
    assert not Path(blessed_comparison["run_dir"]).is_absolute()
    assert (destination / "summary.md").read_text() == (
        "# summary\n- Machine: <machine>\n- Run directory: benchmarks/.artifacts/runs/example\n"
    )
    assert (destination / "validation-report.md").read_text() == (
        "# Validation Report\n"
        "- Run directory: `benchmarks/.artifacts/runs/example`\n"
        "- Machine: <machine>\n"
    )

    comparison = compare_to_baseline(run_dir, "public-seed-v1")
    assert comparison["passed"] is True
