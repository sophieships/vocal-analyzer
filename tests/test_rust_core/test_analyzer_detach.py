"""Other Python threads run while a live session analyzes.

The binding analyzes detached from the interpreter. A thread that needs the interpreter
records the time on each pass of a loop while the main thread analyzes 2 s of audio in
one call, the longest chunk the rolling window accepts. If the call held the interpreter,
no pass could run between its start and its end, so the passes inside the call would span
at most the instants around it. With a Python clock the call attaches again for each of
the two readings per packet.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable

import numpy as np
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import run_config

RATE_HZ = 48_000


def _two_seconds_voiced() -> np.ndarray:
    t = np.arange(2 * RATE_HZ) / RATE_HZ
    return (0.35 * np.sin(2 * np.pi * 180.0 * t) + 0.12 * np.sin(2 * np.pi * 360.0 * t)).astype(
        np.float32
    )


def _passes_during(call: Callable[[], None]) -> tuple[list[float], float, float]:
    """The other thread's passes strictly inside ``call``, and the call's start and end."""
    passes: list[float] = []
    running = threading.Event()
    stop = threading.Event()

    def loop() -> None:
        running.set()
        while not stop.is_set():
            passes.append(time.perf_counter())

    thread = threading.Thread(target=loop)
    thread.start()
    running.wait()
    try:
        started = time.perf_counter()
        call()
        ended = time.perf_counter()
    finally:
        stop.set()
        thread.join()
    return [moment for moment in passes if started < moment < ended], started, ended


def test_another_thread_runs_during_a_long_call() -> None:
    session = vocal_analyzer_core.StreamingAnalyzer(json.dumps(run_config(RATE_HZ).to_dict()))
    samples = _two_seconds_voiced()
    packets: list[str] = []

    def call() -> None:
        packets.append(session.accept_samples(samples, sample_rate_hz=RATE_HZ, timestamp_s=0.0))

    inside, started, ended = _passes_during(call)
    assert len(json.loads(packets[0])) == 100
    assert inside
    assert inside[-1] - inside[0] > 0.5 * (ended - started)


def test_another_thread_runs_during_a_long_call_with_a_python_clock() -> None:
    readings: list[float] = []

    def clock() -> float:
        readings.append(time.perf_counter() * 1000.0)
        return readings[-1]

    session = vocal_analyzer_core.StreamingAnalyzer(
        json.dumps(run_config(RATE_HZ).to_dict()), clock=clock
    )
    samples = _two_seconds_voiced()
    packets: list[str] = []

    def call() -> None:
        packets.append(session.accept_samples(samples, sample_rate_hz=RATE_HZ, timestamp_s=0.0))

    inside, started, ended = _passes_during(call)
    latencies = [packet["status"]["analysis_latency_ms"] for packet in json.loads(packets[0])]
    assert len(latencies) == 100
    assert len(readings) == 200
    assert all(latency >= 0.0 for latency in latencies)
    assert inside
    assert inside[-1] - inside[0] > 0.5 * (ended - started)
