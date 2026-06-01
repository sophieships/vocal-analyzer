"""Tests for the realtime WebSocket loopback perf helper."""

from __future__ import annotations

from pathlib import Path

import pytest

import benchmarks.perf.realtime_websocket as realtime_ws
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import api, realtime_api


def test_websocket_loopback_uses_synthetic_pcm_and_finalizes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(api, "_job_store", JobStore(tmp_path / "jobs"))
    monkeypatch.setattr(
        api._executor,
        "submit",
        lambda *_args, **_kwargs: type("Result", (), {"result": lambda self: None})(),
    )
    monkeypatch.setattr(
        realtime_api,
        "submit_analysis_job_from_audio",
        lambda *_args, **_kwargs: "job-loopback",
    )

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


def test_websocket_loopback_reports_cadence_over_budget(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(api, "_job_store", JobStore(tmp_path / "jobs"))
    monkeypatch.setattr(
        realtime_api,
        "submit_analysis_job_from_audio",
        lambda *_args, **_kwargs: "job-loopback",
    )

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


def test_websocket_loopback_validates_inputs() -> None:
    with pytest.raises(ValueError, match="runs"):
        realtime_ws.measure_realtime_websocket_loopback(runs=0)
    with pytest.raises(ValueError, match="sample_rate_hz"):
        realtime_ws.measure_realtime_websocket_loopback(sample_rate_hz=0)
    with pytest.raises(ValueError, match="duration_s"):
        realtime_ws.measure_realtime_websocket_loopback(duration_s=0.0)
