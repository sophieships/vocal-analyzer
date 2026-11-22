"""Other Python threads run while a live session analyzes.

The binding analyzes detached from the interpreter. A thread that needs the interpreter
counts its passes through a loop while the main thread analyzes 2 s of audio in one call,
the longest chunk the rolling window accepts. Preemption is off for the measurement
(``tests.helpers.interpreter``), so the main thread hands the interpreter over only by
blocking: if the call held it, the count could not change between the call's start and
its end. With a Python clock the call attaches again for each of the two readings per
packet, and the count changes between the two readings of some packet.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers.interpreter import without_preemption
from tests.test_rust_core.analyzer_config import run_config
from tests.test_rust_core.replay import REPO

RATE_HZ = 48_000


def _two_seconds_voiced() -> np.ndarray:
    t = np.arange(2 * RATE_HZ) / RATE_HZ
    return (0.35 * np.sin(2 * np.pi * 180.0 * t) + 0.12 * np.sin(2 * np.pi * 360.0 * t)).astype(
        np.float32
    )


def _passes_during(call: Callable[[list[None]], None]) -> int:
    """How many passes the other thread made during ``call``, which receives the pass list."""
    passes: list[None] = []
    running = threading.Event()
    stop = threading.Event()

    def loop() -> None:
        running.set()
        while not stop.is_set():
            passes.append(None)
            stop.wait(0.001)

    with without_preemption():
        thread = threading.Thread(target=loop)
        thread.start()
        running.wait()
        try:
            before = len(passes)
            call(passes)
            after = len(passes)
        finally:
            stop.set()
            thread.join()
    return after - before


def test_another_thread_runs_during_a_long_call() -> None:
    session = vocal_analyzer_core.StreamingAnalyzer(json.dumps(run_config(RATE_HZ).to_dict()))
    samples = _two_seconds_voiced()
    packets: list[str] = []

    def call(_passes: list[None]) -> None:
        packets.append(session.accept_samples(samples, sample_rate_hz=RATE_HZ, timestamp_s=0.0))

    passes = _passes_during(call)
    assert len(json.loads(packets[0])) == 100
    assert passes > 0


def test_another_thread_runs_during_a_long_call_with_a_python_clock() -> None:
    readings: list[int] = []
    seen: list[list[None]] = []

    def clock() -> float:
        readings.append(len(seen[0]))
        return float(len(readings))

    session = vocal_analyzer_core.StreamingAnalyzer(
        json.dumps(run_config(RATE_HZ).to_dict()), clock=clock
    )
    samples = _two_seconds_voiced()
    packets: list[str] = []

    def call(passes: list[None]) -> None:
        seen.append(passes)
        packets.append(session.accept_samples(samples, sample_rate_hz=RATE_HZ, timestamp_s=0.0))

    _passes_during(call)
    latencies = [packet["status"]["analysis_latency_ms"] for packet in json.loads(packets[0])]
    assert len(latencies) == 100
    assert len(readings) == 200
    assert latencies == [1.0] * 100
    assert any(after > before for before, after in zip(readings[::2], readings[1::2], strict=True))


# Another thread changes the caller's input while the session analyzes it detached. The
# child process prints the packets of that call and of an undisturbed one, then whether the
# change ran before the call returned. A borrow of the input still held at the end of the
# call aborts the child, so the test sees an exit status instead of losing pytest.
_DISTURBED_CALL = """
import json, sys, threading, time
import numpy as np
import vocal_analyzer_core
from tests.test_rust_core.analyzer_config import run_config

case = sys.argv[1]
config = json.dumps(run_config(48_000).to_dict())
t = np.arange(96_000) / 48_000
voiced = (0.35 * np.sin(2 * np.pi * 180.0 * t) + 0.12 * np.sin(2 * np.pi * 360.0 * t)).astype(
    np.float32
)


def analyze(data):
    session = vocal_analyzer_core.StreamingAnalyzer(config, clock=lambda: 0.0)
    if case == "bytearray-cleared":
        return session.accept_pcm_json(data, '{"timestamp_s": 0.0}')
    return session.accept_samples(data, sample_rate_hz=48_000, timestamp_s=0.0)


def change(data):
    if case == "dtype-changed":
        data.dtype = np.uint8
    elif case == "resized":
        data.resize(1, refcheck=False)
    else:
        del data[:]


data = bytearray(voiced.tobytes()) if case == "bytearray-cleared" else voiced.copy()
undisturbed = analyze(bytearray(voiced.tobytes()) if case == "bytearray-cleared" else voiced.copy())
started = threading.Event()
changed_at = []


def disturb():
    started.wait()
    time.sleep(0.01)
    change(data)
    changed_at.append(time.perf_counter())


thread = threading.Thread(target=disturb)
thread.start()
started.set()
disturbed = analyze(data)
returned_at = time.perf_counter()
thread.join()
print(json.dumps({"same": disturbed == undisturbed, "packets": len(json.loads(disturbed)),
                  "changed_during_call": changed_at[0] < returned_at}))
"""


@pytest.mark.parametrize("case", ["dtype-changed", "resized", "bytearray-cleared"])
def test_changing_the_input_during_a_call_leaves_its_packets_alone(
    case: str, tmp_path: Path
) -> None:
    env = {
        **os.environ,
        "PYTHONPATH": str(REPO),
        "VOCAL_ANALYZER_DATA_DIR": str(tmp_path / "data"),
        "VOCAL_ANALYZER_CONFIG_DIR": str(tmp_path / "config"),
    }
    child = subprocess.run(
        [sys.executable, "-c", _DISTURBED_CALL, case],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert child.returncode == 0, child.stderr
    assert json.loads(child.stdout) == {"same": True, "packets": 100, "changed_during_call": True}
