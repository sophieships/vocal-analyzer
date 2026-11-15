"""Tests for realtime performance benchmark helpers."""

import pytest

from benchmarks.perf.realtime import (
    measure_exercise_scoring_latency,
    measure_realtime_stream,
    measure_session_peak_rss,
    run_spread,
)
from benchmarks.perf.run import _build_history_record


def test_measure_realtime_stream_reports_latency_percentiles() -> None:
    result = measure_realtime_stream(runs=1, duration_s=0.120)

    assert result["status"] == "ok"
    assert result["packet_count"] == 6
    assert result["p50_ms"] >= 0
    assert result["p95_ms"] >= result["p50_ms"]
    assert result["p99_ms"] >= result["p95_ms"]
    cadence = result["cadence"]
    assert isinstance(cadence, dict)
    assert cadence["budget_ms"] == 20.0
    assert cadence["over_budget_packets"] >= 0


@pytest.mark.parametrize("analyzer", ["rust", "python"])
def test_each_analyzer_reports_every_runs_packet_times(analyzer: str) -> None:
    result = measure_realtime_stream(runs=2, duration_s=0.120, analyzer=analyzer)

    assert result["analyzer"] == analyzer
    assert result["packet_count"] == 12
    for timing in (result["compute_ms"], result["call_ms"]):
        assert len(timing["per_run"]) == 2
        spread = timing["across_runs"]["max_ms"]
        assert spread["min"] <= spread["median"] <= spread["max"]


def test_run_spread_summarizes_each_run_then_ranges_across_runs() -> None:
    spread = run_spread([[1.0, 2.0, 3.0], [4.0, 6.0, 8.0], []])

    assert spread["per_run"] == [
        {"median_ms": 2.0, "p95_ms": 2.9, "max_ms": 3.0},
        {"median_ms": 6.0, "p95_ms": 7.8, "max_ms": 8.0},
    ]
    assert spread["across_runs"]["median_ms"] == {"median": 4.0, "min": 2.0, "max": 6.0}
    assert spread["across_runs"]["max_ms"] == {"median": 5.5, "min": 3.0, "max": 8.0}


def test_session_peak_rss_runs_one_session_in_a_fresh_process() -> None:
    result = measure_session_peak_rss(analyzer="rust", sample_rate_hz=16_000, duration_s=1)

    assert result["packet_count"] == 50
    assert result["peak_rss_after_mib"] >= result["peak_rss_before_mib"] > 0


def test_measure_realtime_stream_rejects_invalid_runs() -> None:
    with pytest.raises(ValueError, match="runs"):
        measure_realtime_stream(runs=0)


def test_measure_exercise_scoring_latency_reports_exercise_packets() -> None:
    result = measure_exercise_scoring_latency(runs=1, duration_s=0.120)

    assert result["status"] == "ok"
    # The benchmark scores the library's first exercise (a warmup, since the
    # guided ladder added an SOVTE warmup ahead of the drills); assert against
    # the library itself so the id stays correct if the ordering shifts again.
    from vocal_analyzer.exercises.library import build_exercise_library
    from vocal_analyzer.exercises.targets import derive_exercise_target_profile
    from vocal_analyzer.models.profiles import FEMININE_REFERENCE

    expected_id = build_exercise_library(
        derive_exercise_target_profile([]), FEMININE_REFERENCE
    )[0].id
    assert result["exercise_id"] == expected_id
    assert result["packet_count"] == 6
    assert result["p95_ms"] >= 0


def test_perf_history_record_includes_realtime_summary() -> None:
    record = _build_history_record(
        timestamp="20260401T180000Z",
        git={},
        env={},
        file_info={"duration_s": 1.0},
        analysis={"modes": {}},
        memory={},
        scaling_linear=True,
        artifact_dir="/tmp/run",
        realtime={"p95_ms": 3.5, "packet_count": 50},
        realtime_exercise={"p95_ms": 4.5, "packet_count": 50},
    )

    assert record["realtime_p95_ms"] == 3.5
    assert record["realtime_packet_count"] == 50
    assert record["realtime_exercise_p95_ms"] == 4.5
    assert record["realtime_exercise_packet_count"] == 50


def test_default_perf_configs_match_browser() -> None:
    import ast
    import inspect
    import re
    from pathlib import Path

    from benchmarks.perf.realtime import BROWSER_METRICS, measure_realtime_stream
    from benchmarks.perf.realtime_websocket import measure_realtime_websocket_loopback

    app_ts = (Path(__file__).parents[2] / "web/app/studio/realtime-config.ts").read_text()
    match = re.search(r"enabled_metrics:\s*(\[[^]]*\])", app_ts)
    assert match is not None
    assert tuple(ast.literal_eval(match.group(1))) == BROWSER_METRICS
    for measure in (measure_realtime_stream, measure_realtime_websocket_loopback):
        assert inspect.signature(measure).parameters["sample_rate_hz"].default == 48_000
