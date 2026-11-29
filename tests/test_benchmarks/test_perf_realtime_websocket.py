"""Tests for the realtime WebSocket loopback perf helper."""

from __future__ import annotations

from functools import partial
from pathlib import Path

import pytest

import benchmarks.perf.realtime_websocket as realtime_ws
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.app import create_app


def test_websocket_loopback_uses_synthetic_pcm_and_finalizes(tmp_path: Path) -> None:
    durable_store = JobStore(tmp_path / "durable-jobs")
    used_roots = []

    def app_factory(job_store=durable_store, **kwargs):
        assert job_store.root.is_dir()
        used_roots.append(job_store.root)
        return create_app(job_store=job_store, **kwargs)

    result = realtime_ws.measure_realtime_websocket_loopback(
        runs=1,
        duration_s=1.1,
        budget_ms=1_000.0,
        app_factory=app_factory,
    )

    assert result["status"] == "ok"
    assert result["packet_count"] > 0
    assert result["p95_ms"] >= 0.0
    assert result["queue_depth"]["max"] >= 0
    assert result["cadence"]["fell_behind"] is False
    assert result["finalization"]["enabled"] is True
    assert result["finalization"]["job_ids"] == 1
    assert durable_store.list()[0] == []
    (isolated_root,) = used_roots
    assert not isolated_root.exists()


def test_websocket_loopback_reports_cadence_over_budget(tmp_path: Path) -> None:
    result = realtime_ws.measure_realtime_websocket_loopback(
        runs=1,
        duration_s=0.1,
        budget_ms=0.0,
        finalize=False,
        app_factory=partial(create_app, job_store=JobStore(tmp_path / "jobs")),
    )

    assert result["status"] == "ok"
    assert result["cadence"]["over_budget_packets"] == result["packet_count"]
    assert result["cadence"]["fell_behind"] is True
    assert result["finalization"]["enabled"] is False
    assert result["finalization"]["job_ids"] == 0


def test_websocket_send_calls_are_fewer_than_packets(tmp_path: Path) -> None:
    """Bursting a stream coalesces packets into far fewer batch frames.

    The sender emits one ``packet_batch`` frame per drain, so a burst of audio
    produces strictly fewer send calls than packets, with several packets riding
    a single frame.
    """
    result = realtime_ws.measure_realtime_websocket_send_calls(
        duration_s=2.0,
        app_factory=partial(create_app, job_store=JobStore(tmp_path / "jobs")),
    )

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
