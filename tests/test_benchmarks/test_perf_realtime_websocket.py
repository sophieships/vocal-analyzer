"""Tests for the realtime WebSocket loopback perf helper."""

from __future__ import annotations

from pathlib import Path

import pytest

import benchmarks.perf.realtime_websocket as realtime_ws
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime


def test_websocket_loopback_uses_synthetic_pcm_and_finalizes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    durable_store = JobStore(tmp_path / "durable-jobs")
    monkeypatch.setattr(analysis_runtime, "_job_store", durable_store)

    result = realtime_ws.measure_realtime_websocket_loopback(
        runs=1,
        duration_s=1.1,
        budget_ms=1_000.0,
    )

    assert result["status"] == "ok"
    assert result["packet_count"] > 0
    assert result["p95_ms"] >= 0.0
    assert result["queue_depth"]["max"] >= 0
    assert result["cadence"]["fell_behind"] is False
    assert result["finalization"]["enabled"] is True
    assert result["finalization"]["job_ids"] == 1
    assert durable_store.list()[0] == []
    assert analysis_runtime._job_store is durable_store


def test_websocket_loopback_reports_cadence_over_budget(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path / "jobs"))

    result = realtime_ws.measure_realtime_websocket_loopback(
        runs=1,
        duration_s=0.1,
        budget_ms=0.0,
        finalize=False,
    )

    assert result["status"] == "ok"
    assert result["cadence"]["over_budget_packets"] == result["packet_count"]
    assert result["cadence"]["fell_behind"] is True
    assert result["finalization"]["enabled"] is False
    assert result["finalization"]["job_ids"] == 0


def test_websocket_loopback_runs_the_python_reference_behind_the_sessions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path / "jobs"))
    original_manager = realtime_ws.realtime_api.realtime_session_manager

    result = realtime_ws.measure_realtime_websocket_loopback(
        runs=2, duration_s=0.1, budget_ms=1_000.0, finalize=False, analyzer="python"
    )

    assert result["analyzer"] == "python"
    assert len(result["latency_ms"]["per_run"]) == 2
    assert len(result["compute_ms"]["per_run"]) == 2
    assert realtime_ws.realtime_api.realtime_session_manager is original_manager


def test_websocket_send_calls_are_fewer_than_packets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bursting a stream coalesces packets into far fewer batch frames.

    The sender emits one ``packet_batch`` frame per drain, so a burst of audio
    produces strictly fewer send calls than packets, with several packets riding
    a single frame.
    """
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path / "jobs"))

    result = realtime_ws.measure_realtime_websocket_send_calls(duration_s=2.0)

    assert result["status"] == "ok"
    assert result["packet_count"] > 0
    assert result["send_calls"] >= 1
    # One frame per drain: fewer sends than packets, and at least one drain
    # carried multiple packets.
    assert result["send_calls"] < result["packet_count"]
    assert result["max_packets_per_frame"] >= 2


def test_websocket_send_calls_validates_inputs() -> None:
    with pytest.raises(ValueError, match="sample_rate_hz"):
        realtime_ws.measure_realtime_websocket_send_calls(sample_rate_hz=0)
    with pytest.raises(ValueError, match="duration_s"):
        realtime_ws.measure_realtime_websocket_send_calls(duration_s=0.0)
    with pytest.raises(ValueError, match="idle_timeout_s"):
        realtime_ws.measure_realtime_websocket_send_calls(idle_timeout_s=0.0)


def test_websocket_loopback_validates_inputs() -> None:
    with pytest.raises(ValueError, match="runs"):
        realtime_ws.measure_realtime_websocket_loopback(runs=0)
    with pytest.raises(ValueError, match="sample_rate_hz"):
        realtime_ws.measure_realtime_websocket_loopback(sample_rate_hz=0)
    with pytest.raises(ValueError, match="duration_s"):
        realtime_ws.measure_realtime_websocket_loopback(duration_s=0.0)
    with pytest.raises(ValueError, match="receive_timeout_s"):
        realtime_ws.measure_realtime_websocket_loopback(receive_timeout_s=0.0)
