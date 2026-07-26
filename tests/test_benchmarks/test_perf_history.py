"""Tests for benchmarks.perf.history — history I/O and comparison logic."""

import argparse
import json

import pytest

import benchmarks.perf.history as perf_history
from benchmarks.perf.history import (
    _find_run_dir,
    _fraction_change,
    _load_run,
    compare_runs,
    read_history,
    render_comparison,
    render_history,
)


class TestReadHistory:
    def test_main_reports_unreadable_history_file(self, monkeypatch):
        class BrokenPath:
            def exists(self):
                return True

            def read_text(self):
                raise OSError("permission denied")

            def __str__(self):
                return "/tmp/history.jsonl"

        monkeypatch.setattr(perf_history, "PERF_HISTORY_FILE", BrokenPath())
        monkeypatch.setattr(
            perf_history,
            "_parse_args",
            lambda: argparse.Namespace(compare=None, limit=10),
        )

        with pytest.raises(
            SystemExit,
            match=r"Failed to read history file /tmp/history\.jsonl",
        ):
            perf_history.main()

    def test_empty_when_no_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr("benchmarks.perf.history.PERF_HISTORY_FILE", tmp_path / "missing.jsonl")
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
        with pytest.warns(UserWarning, match="Skipping malformed performance history row 2"):
            rows = read_history()
        assert len(rows) == 2

    def test_skips_non_dict_json_lines(self, tmp_path, monkeypatch):
        history_file = tmp_path / "history.jsonl"
        history_file.write_text('{"good": 1}\n[]\n42\n{"also_good": 2}\n')

        monkeypatch.setattr("benchmarks.perf.history.PERF_HISTORY_FILE", history_file)
        rows = read_history()
        assert len(rows) == 2


class TestRenderHistory:
    def test_empty_message(self, tmp_path, monkeypatch):
        monkeypatch.setattr("benchmarks.perf.history.PERF_HISTORY_FILE", tmp_path / "missing.jsonl")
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


class TestFractionChange:
    def test_increase(self):
        assert _fraction_change(100, 130) == pytest.approx(0.3)

    def test_decrease(self):
        assert _fraction_change(100, 80) == pytest.approx(-0.2)

    def test_zero_before(self):
        assert _fraction_change(0, 100) == 0.0

    def test_no_change(self):
        assert _fraction_change(100, 100) == pytest.approx(0.0)


class TestFindRunDir:
    def test_raises_when_no_match(self, tmp_path, monkeypatch):
        monkeypatch.setattr("benchmarks.perf.history.PERF_RUNS_DIR", tmp_path)

        with pytest.raises(
            FileNotFoundError,
            match="No run directory matching prefix '20260401'",
        ):
            _find_run_dir("20260401")

    def test_raises_when_prefix_is_ambiguous(self, tmp_path, monkeypatch):
        monkeypatch.setattr("benchmarks.perf.history.PERF_RUNS_DIR", tmp_path)
        (tmp_path / "20260401T100000Z-aaa").mkdir()
        (tmp_path / "20260401T100500Z-bbb").mkdir()

        with pytest.raises(ValueError, match="Ambiguous prefix '20260401T10'"):
            _find_run_dir("20260401T10")


class TestLoadRun:
    def test_raises_when_results_json_missing(self, tmp_path):
        run_dir = tmp_path / "run"
        run_dir.mkdir()

        with pytest.raises(FileNotFoundError, match=r"No results\.json in"):
            _load_run(run_dir)

    def test_raises_with_path_for_invalid_json(self, tmp_path):
        run_dir = tmp_path / "run"
        run_dir.mkdir()
        (run_dir / "results.json").write_text("{not-json")

        with pytest.raises(ValueError, match=r"Invalid JSON in .*results.json"):
            _load_run(run_dir)

    def test_rejects_non_object_payload(self, tmp_path):
        run_dir = tmp_path / "run"
        run_dir.mkdir()
        (run_dir / "results.json").write_text("[]")

        with pytest.raises(ValueError, match=r"Expected JSON object in .*results.json"):
            _load_run(run_dir)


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

    def test_warns_for_moderate_regression(self, two_runs):
        _dir_a, dir_b, base = two_runs
        warned = json.loads(json.dumps(base))
        warned["analysis"]["modes"]["both"]["median_ms"] = 3600
        (dir_b / "results.json").write_text(json.dumps(warned))

        result = compare_runs("20260401T100000Z", "20260401T120000Z")
        both_finding = next(f for f in result["findings"] if f["metric"] == "both_median_ms")
        assert both_finding["severity"] == "warn"
        assert both_finding["change_pct"] == 20.0

    def test_reports_the_exercise_scoring_lane(self, two_runs):
        # The severity thresholds themselves are covered by the analysis-mode
        # and memory tests (all three lanes share _severity); this pins only
        # that the exercise lane's finding is emitted at all.
        dir_a, dir_b, base = two_runs
        before = json.loads(json.dumps(base))
        before["realtime_exercise"] = {"p95_ms": 5.0}
        after = json.loads(json.dumps(before))
        after["realtime_exercise"]["p95_ms"] = 7.0
        (dir_a / "results.json").write_text(json.dumps(before))
        (dir_b / "results.json").write_text(json.dumps(after))

        result = compare_runs("20260401T100000Z", "20260401T120000Z")

        assert any(
            item["metric"] == "realtime_exercise_p95_ms" for item in result["findings"]
        )

    def test_fails_when_exercise_scoring_lane_disappears(self, two_runs):
        dir_a, dir_b, base = two_runs
        before = json.loads(json.dumps(base))
        before["realtime_exercise"] = {"p95_ms": 5.0}
        (dir_a / "results.json").write_text(json.dumps(before))
        (dir_b / "results.json").write_text(json.dumps(base))

        result = compare_runs("20260401T100000Z", "20260401T120000Z")

        finding = next(
            item
            for item in result["findings"]
            if item["metric"] == "realtime_exercise_p95_ms"
        )
        assert finding == {
            "metric": "realtime_exercise_p95_ms",
            "before": 5.0,
            "after": 0.0,
            "change_pct": 100.0,
            "severity": "fail",
        }
        assert result["has_regression"] is True

    def test_errors_when_no_metrics_are_comparable(self, two_runs):
        dir_a, dir_b, _base = two_runs
        empty_a = {"analysis": {"modes": {}}, "memory": {"peak_rss_mb": 0}}
        empty_b = {"analysis": {"modes": {}}, "memory": {"peak_rss_mb": 0}}
        (dir_a / "results.json").write_text(json.dumps(empty_a))
        (dir_b / "results.json").write_text(json.dumps(empty_b))

        with pytest.raises(ValueError, match="No comparable metrics found"):
            compare_runs("20260401T100000Z", "20260401T120000Z")

    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            (
                {"analysis": [], "memory": {"peak_rss_mb": 500}},
                r"Expected object for .*\.analysis",
            ),
            (
                {"analysis": {"modes": []}, "memory": {"peak_rss_mb": 500}},
                r"Expected object for .*\.analysis\.modes",
            ),
            (
                {"analysis": {"modes": {"both": []}}, "memory": {"peak_rss_mb": 500}},
                r"Expected object for .*\.analysis\.modes\.both",
            ),
            (
                {"analysis": {"modes": {}}, "memory": []},
                r"Expected object for .*\.memory",
            ),
        ],
    )
    def test_rejects_malformed_nested_payloads(self, two_runs, payload, message):
        dir_a, dir_b, _base = two_runs
        valid = {
            "analysis": {
                "modes": {
                    "whole": {"median_ms": 1000},
                    "per_vowel": {"median_ms": 2000},
                    "both": {"median_ms": 3000},
                }
            },
            "memory": {"peak_rss_mb": 500},
        }
        (dir_a / "results.json").write_text(json.dumps(payload))
        (dir_b / "results.json").write_text(json.dumps(valid))

        with pytest.raises(ValueError, match=message):
            compare_runs("20260401T100000Z", "20260401T120000Z")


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
