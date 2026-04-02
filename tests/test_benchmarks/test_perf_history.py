"""Tests for benchmarks.perf.history — history I/O and comparison logic."""

import json

import pytest

from benchmarks.perf.history import (
    _pct_change,
    compare_runs,
    read_history,
    render_comparison,
    render_history,
)


class TestReadHistory:
    def test_empty_when_no_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "benchmarks.perf.history.PERF_HISTORY_FILE", tmp_path / "missing.jsonl"
        )
        assert read_history() == []

    def test_round_trip(self, tmp_path, monkeypatch):
        history_file = tmp_path / "history.jsonl"
        record = {"timestamp": "20260401T180000Z", "both_median_ms": 15000}
        history_file.write_text(json.dumps(record) + "\n")

        monkeypatch.setattr("benchmarks.perf.history.PERF_HISTORY_FILE", history_file)
        rows = read_history()
        assert len(rows) == 1
        assert rows[0]["timestamp"] == "20260401T180000Z"

    def test_skips_malformed_lines(self, tmp_path, monkeypatch):
        history_file = tmp_path / "history.jsonl"
        history_file.write_text('{"good": 1}\nnot-json\n{"also_good": 2}\n')

        monkeypatch.setattr("benchmarks.perf.history.PERF_HISTORY_FILE", history_file)
        rows = read_history()
        assert len(rows) == 2


class TestRenderHistory:
    def test_empty_message(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "benchmarks.perf.history.PERF_HISTORY_FILE", tmp_path / "missing.jsonl"
        )
        output = render_history()
        assert "No performance benchmark history" in output

    def test_with_records(self, tmp_path, monkeypatch):
        history_file = tmp_path / "history.jsonl"
        record = {
            "timestamp": "20260401T180000Z",
            "branch": "main",
            "short_sha": "abc1234",
            "machine": "test-machine",
            "fixture_duration_s": 329.0,
            "both_median_ms": 15000,
            "whole_median_ms": 9500,
            "peak_rss_mb": 1352,
            "scaling_linear": True,
        }
        history_file.write_text(json.dumps(record) + "\n")
        monkeypatch.setattr("benchmarks.perf.history.PERF_HISTORY_FILE", history_file)

        output = render_history()
        assert "main" in output
        assert "abc1234" in output
        assert "15000" in output


class TestPctChange:
    def test_increase(self):
        assert _pct_change(100, 130) == pytest.approx(0.3)

    def test_decrease(self):
        assert _pct_change(100, 80) == pytest.approx(-0.2)

    def test_zero_before(self):
        assert _pct_change(0, 100) == 0.0

    def test_no_change(self):
        assert _pct_change(100, 100) == pytest.approx(0.0)


class TestCompareRuns:
    @pytest.fixture
    def two_runs(self, tmp_path, monkeypatch):
        """Create two run directories with results.json."""
        monkeypatch.setattr("benchmarks.perf.history.PERF_RUNS_DIR", tmp_path)
        # Also patch write_json destination so comparison.json lands in tmp_path.
        monkeypatch.setattr(
            "benchmarks.perf.history.write_json",
            lambda path, payload: path.write_text(json.dumps(payload)),
        )

        dir_a = tmp_path / "20260401T100000Z-aaa"
        dir_b = tmp_path / "20260401T120000Z-bbb"
        dir_a.mkdir()
        dir_b.mkdir()

        base_result = {
            "analysis": {
                "modes": {
                    "whole": {"median_ms": 1000},
                    "per_vowel": {"median_ms": 2000},
                    "both": {"median_ms": 3000},
                }
            },
            "memory": {"peak_rss_mb": 500},
        }

        (dir_a / "results.json").write_text(json.dumps(base_result))
        return dir_a, dir_b, base_result

    def test_detects_regression(self, two_runs):
        _dir_a, dir_b, base = two_runs
        # 40% regression in both mode.
        regressed = json.loads(json.dumps(base))
        regressed["analysis"]["modes"]["both"]["median_ms"] = 4200
        (dir_b / "results.json").write_text(json.dumps(regressed))

        result = compare_runs("20260401T100000Z", "20260401T120000Z")
        assert result["has_regression"] is True
        both_finding = next(f for f in result["findings"] if f["metric"] == "both_median_ms")
        assert both_finding["severity"] == "fail"
        assert both_finding["change_pct"] == 40.0

    def test_detects_improvement(self, two_runs):
        _dir_a, dir_b, base = two_runs
        # 20% improvement in both mode.
        improved = json.loads(json.dumps(base))
        improved["analysis"]["modes"]["both"]["median_ms"] = 2400
        (dir_b / "results.json").write_text(json.dumps(improved))

        result = compare_runs("20260401T100000Z", "20260401T120000Z")
        both_finding = next(f for f in result["findings"] if f["metric"] == "both_median_ms")
        assert both_finding["change_pct"] == -20.0
        assert both_finding["severity"] == "ok"

    def test_no_regression_within_threshold(self, two_runs):
        _dir_a, dir_b, base = two_runs
        # 5% slower — within tolerance.
        slight = json.loads(json.dumps(base))
        slight["analysis"]["modes"]["both"]["median_ms"] = 3150
        (dir_b / "results.json").write_text(json.dumps(slight))

        result = compare_runs("20260401T100000Z", "20260401T120000Z")
        assert result["has_regression"] is False


class TestRenderComparison:
    def test_renders_findings(self):
        result = {
            "run_a": "20260401T100000Z-aaa",
            "run_b": "20260401T120000Z-bbb",
            "findings": [
                {
                    "metric": "both_median_ms",
                    "before": 3000,
                    "after": 4200,
                    "change_pct": 40.0,
                    "severity": "fail",
                },
            ],
            "has_regression": True,
        }
        output = render_comparison(result)
        assert "both_median_ms" in output
        assert "+40.0%" in output
        assert "FAIL" in output
        assert "Regressions detected" in output
