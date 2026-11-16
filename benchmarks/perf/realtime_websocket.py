"""Realtime WebSocket loopback performance measurement.

``python -m benchmarks.perf.realtime_websocket`` runs the loopback once with each live
analyzer behind the server's sessions, on the same stream, and prints both as JSON.
"""

from __future__ import annotations

import argparse
import functools
import json
import tempfile
import time
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from types import SimpleNamespace
from typing import Any

import numpy as np
from fastapi.testclient import TestClient

from benchmarks.perf.realtime import ANALYZERS, BROWSER_METRICS, run_spread
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime, realtime_api
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.realtime_sessions import RealtimeSession, RealtimeSessionManager

REALTIME_WS_URL = "/api/v1/realtime/ws"
DEFAULT_RECEIVE_TIMEOUT_S = 5.0


def measure_realtime_websocket_loopback(
    *,
    runs: int = 3,
    sample_rate_hz: int = 48_000,
    duration_s: float = 1.1,
    packet_duration_s: float = 0.020,
    budget_ms: float = 20.0,
    finalize: bool = True,
    isolate_jobs: bool = True,
    receive_timeout_s: float = DEFAULT_RECEIVE_TIMEOUT_S,
    app_factory: Callable[[], Any] = create_app,
    analyzer: str = "rust",
) -> dict[str, object]:
    """Measure synthetic PCM streaming through the local WebSocket endpoint.

    ``latency_ms`` is the time from sending a chunk to receiving its packet, and
    ``compute_ms`` the analyzer's own time for that packet, each with every run's median,
    p95 and max and their spread across runs (``run_spread``).
    """
    if runs < 1:
        raise ValueError("runs must be >= 1")
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    if duration_s <= 0:
        raise ValueError("duration_s must be positive")
    if packet_duration_s <= 0:
        raise ValueError("packet_duration_s must be positive")
    if receive_timeout_s <= 0:
        raise ValueError("receive_timeout_s must be positive")

    samples = _synthetic_stream(sample_rate_hz=sample_rate_hz, duration_s=duration_s)
    packet_samples = max(1, round(packet_duration_s * sample_rate_hz))
    chunks = [
        samples[start : start + packet_samples] for start in range(0, len(samples), packet_samples)
    ]
    config = RealtimeConfig(
        sample_rate_hz=sample_rate_hz,
        enabled_metrics=BROWSER_METRICS,
        packet_duration_s=packet_duration_s,
    )

    packet_latencies_ms: list[float] = []
    latency_runs: list[list[float]] = []
    compute_runs: list[list[float]] = []
    stop_latencies_ms: list[float] = []
    queue_depths: list[int] = []
    dropped_packets = 0
    job_ids = 0

    with (
        _isolated_realtime_jobs(enabled=isolate_jobs and finalize),
        _sessions_running(analyzer),
    ):
        for _ in range(runs):
            latency_runs.append([])
            compute_runs.append([])
            with (
                TestClient(app_factory()) as client,
                client.websocket_connect(REALTIME_WS_URL) as websocket,
            ):
                websocket.send_json({"type": "start", "config": config.to_dict()})
                started = _receive_json_with_timeout(
                    websocket,
                    timeout_s=receive_timeout_s,
                )
                if started.get("type") != "started":
                    raise RuntimeError(f"Realtime WebSocket did not start: {started}")

                for chunk in chunks:
                    started_at = time.perf_counter()
                    websocket.send_bytes(chunk.astype("<f4", copy=False).tobytes())
                    packet = _receive_until_packet(
                        websocket,
                        timeout_s=receive_timeout_s,
                    )
                    packet_latencies_ms.append((time.perf_counter() - started_at) * 1000.0)
                    latency_runs[-1].append(packet_latencies_ms[-1])
                    status = packet.get("status", {})
                    if isinstance(status, dict):
                        compute_runs[-1].append(float(status.get("analysis_latency_ms") or 0.0))
                        queue_depths.append(int(status.get("queue_depth") or 0))
                        dropped_packets = max(
                            dropped_packets,
                            int(status.get("dropped_packets") or 0),
                        )

                started_at = time.perf_counter()
                websocket.send_json({"type": "stop" if finalize else "discard"})
                final_message = _receive_until(
                    websocket,
                    "stopped" if finalize else "discarded",
                    timeout_s=receive_timeout_s,
                )
                stop_latencies_ms.append((time.perf_counter() - started_at) * 1000.0)
                if final_message.get("job_id"):
                    job_ids += 1

    if not packet_latencies_ms:
        return {"status": "skipped", "reason": "no packets emitted"}

    over_budget_packets = sum(1 for latency in packet_latencies_ms if latency > budget_ms)
    max_queue_depth = max(queue_depths, default=0)
    return {
        "status": "ok",
        "analyzer": analyzer,
        "runs": runs,
        "sample_rate_hz": sample_rate_hz,
        "enabled_metrics": list(BROWSER_METRICS),
        "duration_s": duration_s,
        "packet_duration_s": packet_duration_s,
        "packet_count": len(packet_latencies_ms),
        "p50_ms": _percentile(packet_latencies_ms, 50),
        "p95_ms": _percentile(packet_latencies_ms, 95),
        "p99_ms": _percentile(packet_latencies_ms, 99),
        "latency_ms": run_spread(latency_runs),
        "compute_ms": run_spread(compute_runs),
        "queue_depth": {
            "max": max_queue_depth,
            "dropped_packets": dropped_packets,
        },
        "cadence": {
            "budget_ms": budget_ms,
            "over_budget_packets": over_budget_packets,
            "fell_behind": bool(over_budget_packets or max_queue_depth or dropped_packets),
        },
        "finalization": {
            "enabled": finalize,
            "job_ids": job_ids,
            "p50_ms": _percentile(stop_latencies_ms, 50),
            "p95_ms": _percentile(stop_latencies_ms, 95),
        },
    }


def measure_realtime_websocket_send_calls(
    *,
    sample_rate_hz: int = 48_000,
    duration_s: float = 2.0,
    packet_duration_s: float = 0.020,
    idle_timeout_s: float = 0.5,
    receive_timeout_s: float = DEFAULT_RECEIVE_TIMEOUT_S,
    app_factory: Callable[[], Any] = create_app,
) -> dict[str, object]:
    """Count WebSocket send calls (batch frames) against packets for one stream.

    The sender coalesces a drain's packets into a single ``packet_batch`` frame,
    so a burst of audio produces far fewer send calls than packets. Streaming a
    burst without reading lets several packets accumulate per server-side drain;
    the returned ``send_calls`` is the number of frames, ``packet_count`` the
    number of packets they carried.

    This measures the transport, so it runs ``levels`` only: with the full
    browser metric set the analyzer paces the stream, each drain finds a single
    packet, and the idle deadline cuts the burst off partway through.
    """
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    if duration_s <= 0:
        raise ValueError("duration_s must be positive")
    if packet_duration_s <= 0:
        raise ValueError("packet_duration_s must be positive")
    if idle_timeout_s <= 0:
        raise ValueError("idle_timeout_s must be positive")

    samples = _synthetic_stream(sample_rate_hz=sample_rate_hz, duration_s=duration_s)
    packet_samples = max(1, round(packet_duration_s * sample_rate_hz))
    chunks = [
        samples[start : start + packet_samples] for start in range(0, len(samples), packet_samples)
    ]
    config = RealtimeConfig(
        sample_rate_hz=sample_rate_hz,
        enabled_metrics=("levels",),
        packet_duration_s=packet_duration_s,
    )

    send_calls = 0
    packet_count = 0
    max_packets_per_frame = 0
    with (
        TestClient(app_factory()) as client,
        client.websocket_connect(REALTIME_WS_URL) as websocket,
    ):
        websocket.send_json({"type": "start", "config": config.to_dict()})
        started = _receive_json_with_timeout(websocket, timeout_s=receive_timeout_s)
        if started.get("type") != "started":
            raise RuntimeError(f"Realtime WebSocket did not start: {started}")

        # Burst the whole stream, then drain frames until the output goes quiet.
        for chunk in chunks:
            websocket.send_bytes(chunk.astype("<f4", copy=False).tobytes())
        while True:
            try:
                message = _receive_json_with_timeout(websocket, timeout_s=idle_timeout_s)
            except TimeoutError:
                break
            message_type = message.get("type")
            if message_type == "error":
                raise RuntimeError(f"Realtime WebSocket error: {message}")
            if message_type != "packet_batch":
                continue
            packets = message.get("packets")
            if not isinstance(packets, list):
                raise RuntimeError(f"Realtime WebSocket batch payload was invalid: {message}")
            send_calls += 1
            packet_count += len(packets)
            max_packets_per_frame = max(max_packets_per_frame, len(packets))

    if packet_count == 0:
        return {"status": "skipped", "reason": "no packets emitted"}
    return {
        "status": "ok",
        "packet_count": packet_count,
        "send_calls": send_calls,
        "max_packets_per_frame": max_packets_per_frame,
        "mean_packets_per_frame": round(packet_count / send_calls, 3),
    }


def _receive_until_packet(websocket, *, timeout_s: float) -> dict[str, object]:
    # The server coalesces a drain's packets into one ``packet_batch`` frame;
    # this loopback sends one chunk then waits, so each batch carries a single
    # packet, but read defensively and take the first.
    message = _receive_until(websocket, "packet_batch", timeout_s=timeout_s)
    packets = message.get("packets")
    if not isinstance(packets, list) or not packets or not isinstance(packets[0], dict):
        raise RuntimeError(f"Realtime WebSocket packet payload was invalid: {message}")
    return packets[0]


@contextmanager
def _sessions_running(analyzer: str):
    """Give the server's realtime sessions the named analyzer for the measurement."""
    factory = functools.partial(RealtimeSession, analyzer_factory=ANALYZERS[analyzer])
    original = realtime_api.realtime_session_manager
    realtime_api.realtime_session_manager = RealtimeSessionManager(session_factory=factory)
    try:
        yield
    finally:
        realtime_api.realtime_session_manager = original


@contextmanager
def _isolated_realtime_jobs(*, enabled: bool):
    if not enabled:
        yield
        return

    original_store = analysis_runtime._job_store
    original_submit = analysis_runtime._executor.submit
    with tempfile.TemporaryDirectory(prefix="vocal-analyzer-realtime-bench-") as temp_dir:
        analysis_runtime._job_store = JobStore(Path(temp_dir) / "jobs")
        analysis_runtime._executor.submit = lambda *_args, **_kwargs: SimpleNamespace(
            result=lambda: None
        )
        try:
            yield
        finally:
            analysis_runtime._job_store = original_store
            analysis_runtime._executor.submit = original_submit


def _receive_until(
    websocket,
    message_type: str,
    *,
    timeout_s: float,
) -> dict[str, object]:
    deadline = time.monotonic() + timeout_s
    while True:
        remaining_s = deadline - time.monotonic()
        if remaining_s <= 0:
            raise TimeoutError(f"Timed out waiting for realtime WebSocket message {message_type!r}")
        message = _receive_json_with_timeout(websocket, timeout_s=remaining_s)
        if message.get("type") == "error":
            raise RuntimeError(f"Realtime WebSocket error: {message}")
        if message.get("type") == message_type:
            return message


def _receive_json_with_timeout(websocket, *, timeout_s: float) -> dict[str, object]:
    results: Queue[tuple[bool, object]] = Queue(maxsize=1)

    def receive() -> None:
        try:
            results.put((True, websocket.receive_json()))
        except BaseException as exc:
            results.put((False, exc))

    Thread(target=receive, daemon=True).start()
    try:
        ok, value = results.get(timeout=timeout_s)
    except Empty as exc:
        raise TimeoutError("Timed out waiting for realtime WebSocket JSON.") from exc
    if ok:
        if not isinstance(value, dict):
            raise RuntimeError(f"Realtime WebSocket JSON was not an object: {value!r}")
        return value
    if isinstance(value, BaseException):
        raise value
    raise RuntimeError(f"Realtime WebSocket receive failed: {value!r}")


def _synthetic_stream(*, sample_rate_hz: int, duration_s: float) -> np.ndarray:
    t = np.arange(round(sample_rate_hz * duration_s), dtype=np.float64) / sample_rate_hz
    voiced = 0.35 * np.sin(2.0 * np.pi * 180.0 * t)
    harmonic = 0.12 * np.sin(2.0 * np.pi * 360.0 * t)
    return (voiced + harmonic).astype(np.float32)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    return round(float(np.percentile(values, percentile)), 3)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--analyzer", choices=sorted(ANALYZERS), nargs="+", default=["rust", "python"]
    )
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--duration-s", type=float, default=10.0)
    parser.add_argument("--sample-rate-hz", type=int, default=48_000)
    args = parser.parse_args(argv)
    results = {
        name: measure_realtime_websocket_loopback(
            runs=args.runs,
            sample_rate_hz=args.sample_rate_hz,
            duration_s=args.duration_s,
            analyzer=name,
        )
        for name in args.analyzer
    }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
