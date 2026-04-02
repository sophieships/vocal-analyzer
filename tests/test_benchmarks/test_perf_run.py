"""Tests for benchmarks.perf.run helper and CLI validation paths."""

from __future__ import annotations

import argparse
import json

import pytest

import benchmarks.perf.run as perf_run


class TestBuildHistoryRecord:
    def test_uses_defaults_for_missing_metadata(self):
        record = perf_run._build_history_record(
            timestamp="20260401T180000Z",
            git={},
            env={},
            file_info={"duration_s": 120.0},
            analysis={"modes": {}},
            memory={},
            scaling_linear=True,
            artifact_dir="/tmp/run",
        )

        assert record["branch"] == "unknown"
        assert record["short_sha"] == "unknown"
        assert record["machine"] == "unknown"
        assert record["both_median_ms"] is None
        assert record["artifact_dir"] == "/tmp/run"


class TestAppendHistory:
    def test_writes_jsonl_record(self, tmp_path, monkeypatch):
        history_file = tmp_path / "history.jsonl"
        monkeypatch.setattr(perf_run, "PERF_HISTORY_FILE", history_file)
        monkeypatch.setattr(perf_run, "ensure_perf_layout", lambda: None)

        perf_run._append_history({"timestamp": "20260401T180000Z", "both_median_ms": 123})

        rows = history_file.read_text().splitlines()
        assert len(rows) == 1
        assert json.loads(rows[0])["both_median_ms"] == 123


class TestParseScalingDurations:
    def test_uses_defaults_when_missing(self):
        assert perf_run._parse_scaling_durations(None) == perf_run.DEFAULT_SCALING_DURATIONS

    def test_parses_positive_ints_and_full(self):
        assert perf_run._parse_scaling_durations("30, 60, full") == [30, 60, "full"]

    @pytest.mark.parametrize("raw", ["", "30,oops,full", "0,full", "-5"])
    def test_rejects_invalid_values(self, raw):
        with pytest.raises(ValueError):
            perf_run._parse_scaling_durations(raw)


class TestPrintSummary:
    def test_includes_actual_fixture_path(self, capsys, tmp_path):
        fixture_path = tmp_path / "custom.wav"
        perf_run._print_summary(
            fixture_path=fixture_path,
            file_info={"duration_s": 10.0, "channels": 1, "sample_rate": 44100},
            git={"short_sha": "abc1234", "branch": "feat/perf", "dirty": False},
            env={"machine": "box", "platform": "macOS", "python_version": "3.12.0"},
            imports={"parselmouth_ms": 1.0, "vocal_analyzer_ms": 2.0},
            analysis={
                "modes": {
                    "whole": {"median_ms": 1.0, "min_ms": 1.0, "max_ms": 1.0, "std_ms": 0.0},
                    "per_vowel": {
                        "median_ms": 2.0,
                        "min_ms": 2.0,
                        "max_ms": 2.0,
                        "std_ms": 0.0,
                    },
                    "both": {"median_ms": 3.0, "min_ms": 3.0, "max_ms": 3.0, "std_ms": 0.0},
                }
            },
            memory={"peak_rss_mb": 100.0, "analysis_peak_mb": 10.0},
            scaling=[{"duration_s": 10.0, "both_ms": 3.0, "ms_per_s": 0.3}],
            scaling_linear=True,
            run_dir=tmp_path / "run-dir",
        )

        output = capsys.readouterr().out
        assert str(fixture_path) in output


class TestMainValidation:
    def test_rejects_runs_below_one(self, tmp_path, monkeypatch):
        fixture = tmp_path / "fixture.wav"
        fixture.write_text("fixture")
        monkeypatch.setattr(
            perf_run,
            "_parse_args",
            lambda: argparse.Namespace(fixture=fixture, runs=0, scaling_durations=None),
        )

        with pytest.raises(SystemExit, match="--runs must be >= 1"):
            perf_run.main()

    def test_rejects_invalid_scaling_durations(self, tmp_path, monkeypatch):
        fixture = tmp_path / "fixture.wav"
        fixture.write_text("fixture")
        monkeypatch.setattr(
            perf_run,
            "_parse_args",
            lambda: argparse.Namespace(fixture=fixture, runs=1, scaling_durations="30,oops,full"),
        )

        with pytest.raises(SystemExit, match="Invalid scaling duration 'oops'"):
            perf_run.main()
