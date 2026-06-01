"""Realtime WebSocket loopback performance measurement."""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
from fastapi.testclient import TestClient

from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import api as web_api
from vocal_analyzer.web.app import create_app

REALTIME_WS_URL = "/api/v1/realtime/ws"


def measure_realtime_websocket_loopback(
    *,
    runs: int = 3,
    sample_rate_hz: int = 16_000,
    duration_s: float = 1.1,
    packet_duration_s: float = 0.020,
    budget_ms: float = 20.0,
    finalize: bool = True,
    isolate_jobs: bool = True,
    app_factory: Callable[[], Any] = create_app,
) -> dict[str, object]:
    """Measure synthetic PCM streaming through the local WebSocket endpoint."""
    if runs < 1:
        raise ValueError("runs must be >= 1")
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    if duration_s <= 0:
        raise ValueError("duration_s must be positive")
    if packet_duration_s <= 0:
        raise ValueError("packet_duration_s must be positive")

    samples = _synthetic_stream(sample_rate_hz=sample_rate_hz, duration_s=duration_s)
    packet_samples = max(1, round(packet_duration_s * sample_rate_hz))
    chunks = [
        samples[start:start + packet_samples]
        for start in range(0, len(samples), packet_samples)
    ]
    config = RealtimeConfig(
        sample_rate_hz=sample_rate_hz,
        enabled_metrics=("levels",),
        packet_duration_s=packet_duration_s,
    )

    packet_latencies_ms: list[float] = []
    stop_latencies_ms: list[float] = []
    queue_depths: list[int] = []
    dropped_packets = 0
    job_ids = 0

    with _isolated_realtime_jobs(enabled=isolate_jobs and finalize):
        for _ in range(runs):
            with (
                TestClient(app_factory()) as client,
                client.websocket_connect(REALTIME_WS_URL) as websocket,
            ):
                websocket.send_json({"type": "start", "config": config.to_dict()})
                started = websocket.receive_json()
                if started.get("type") != "started":
                    raise RuntimeError(f"Realtime WebSocket did not start: {started}")

                for chunk in chunks:
                    started_at = time.perf_counter()
                    websocket.send_bytes(chunk.astype("<f4", copy=False).tobytes())
                    packet = _receive_until_packet(websocket)
                    packet_latencies_ms.append((time.perf_counter() - started_at) * 1000.0)
                    status = packet.get("status", {})
                    if isinstance(status, dict):
                        queue_depths.append(int(status.get("queue_depth") or 0))
                        dropped_packets = max(
                            dropped_packets,
                            int(status.get("dropped_packets") or 0),
                        )

                started_at = time.perf_counter()
                websocket.send_json({"type": "stop" if finalize else "discard"})
                final_message = _receive_until(websocket, "stopped" if finalize else "discarded")
                stop_latencies_ms.append((time.perf_counter() - started_at) * 1000.0)
                if final_message.get("job_id"):
                    job_ids += 1

    if not packet_latencies_ms:
        return {"status": "skipped", "reason": "no packets emitted"}

    over_budget_packets = sum(1 for latency in packet_latencies_ms if latency > budget_ms)
    max_queue_depth = max(queue_depths, default=0)
    return {
        "status": "ok",
        "runs": runs,
        "sample_rate_hz": sample_rate_hz,
        "duration_s": duration_s,
        "packet_duration_s": packet_duration_s,
        "packet_count": len(packet_latencies_ms),
        "p50_ms": _percentile(packet_latencies_ms, 50),
        "p95_ms": _percentile(packet_latencies_ms, 95),
        "p99_ms": _percentile(packet_latencies_ms, 99),
        "queue_depth": {
            "max": max_queue_depth,
            "dropped_packets": dropped_packets,
        },
        "cadence": {
            "budget_ms": budget_ms,
            "over_budget_packets": over_budget_packets,
            "fell_behind": bool(
                over_budget_packets or max_queue_depth or dropped_packets
            ),
        },
        "finalization": {
            "enabled": finalize,
            "job_ids": job_ids,
            "p50_ms": _percentile(stop_latencies_ms, 50),
            "p95_ms": _percentile(stop_latencies_ms, 95),
        },
    }


def _receive_until_packet(websocket) -> dict[str, object]:
    message = _receive_until(websocket, "packet")
    packet = message.get("packet")
    if not isinstance(packet, dict):
        raise RuntimeError(f"Realtime WebSocket packet payload was invalid: {message}")
    return packet


@contextmanager
def _isolated_realtime_jobs(*, enabled: bool):
    if not enabled:
        yield
        return

    original_store = web_api._job_store
    original_submit = web_api._executor.submit
    with tempfile.TemporaryDirectory(prefix="vocal-analyzer-realtime-bench-") as temp_dir:
        web_api._job_store = JobStore(Path(temp_dir) / "jobs")
        web_api._executor.submit = lambda *_args, **_kwargs: SimpleNamespace(
            result=lambda: None
        )
        try:
            yield
        finally:
            web_api._job_store = original_store
            web_api._executor.submit = original_submit


def _receive_until(websocket, message_type: str) -> dict[str, object]:
    while True:
        message = websocket.receive_json()
        if message.get("type") == "error":
            raise RuntimeError(f"Realtime WebSocket error: {message}")
        if message.get("type") == message_type:
            return message


def _synthetic_stream(*, sample_rate_hz: int, duration_s: float) -> np.ndarray:
    t = np.arange(round(sample_rate_hz * duration_s), dtype=np.float64) / sample_rate_hz
    voiced = 0.35 * np.sin(2.0 * np.pi * 180.0 * t)
    harmonic = 0.12 * np.sin(2.0 * np.pi * 360.0 * t)
    return (voiced + harmonic).astype(np.float32)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    return round(float(np.percentile(values, percentile)), 3)
