"""Tests for realtime performance benchmark helpers."""

import pytest

from benchmarks.perf.realtime import (
    measure_exercise_scoring_latency,
    measure_realtime_stream,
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

    expected_id = build_exercise_library(derive_exercise_target_profile([]))[0].id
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
