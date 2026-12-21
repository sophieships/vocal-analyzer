"""Other Python threads run while a live session analyzes.

The binding analyzes detached from the interpreter. An observer thread that needs the
interpreter counts its passes through a loop while the main thread analyzes 2 s of audio
in one call, the longest chunk the rolling window accepts. Preemption is off for the
measurement (``tests.helpers.interpreter``), so the main thread hands the interpreter over
only by blocking: if the call held it, the count could not change between the call's start
and its end. The call repeats with a new session until the count changes during one, so a
host too loaded to schedule the observer during a single call does not fail the test. With
a Python clock the call attaches again for each of the two readings per packet, and the
count changes between the two readings of some packet.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers.interpreter import observer_runs_during
from tests.test_rust_core.analyzer_config import run_config
from tests.test_rust_core.replay import REPO

RATE_HZ = 48_000


def _two_seconds_voiced() -> np.ndarray:
    t = np.arange(2 * RATE_HZ) / RATE_HZ
    return (0.35 * np.sin(2 * np.pi * 180.0 * t) + 0.12 * np.sin(2 * np.pi * 360.0 * t)).astype(
        np.float32
    )


def test_another_thread_runs_during_a_long_call() -> None:
    samples = _two_seconds_voiced()
    packet_counts: list[int] = []

    def attempt(passes: list[None]) -> bool:
        session = vocal_analyzer_core.StreamingAnalyzer(json.dumps(run_config(RATE_HZ).to_dict()))
        before = len(passes)
        packets = session.accept_samples(samples, sample_rate_hz=RATE_HZ, timestamp_s=0.0)
        after = len(passes)
        packet_counts.append(len(json.loads(packets)))
        return after > before

    assert observer_runs_during(attempt)
    assert set(packet_counts) == {100}


def test_another_thread_runs_during_a_long_call_with_a_python_clock() -> None:
    samples = _two_seconds_voiced()
    latencies: list[list[float]] = []

    def attempt(passes: list[None]) -> bool:
        readings: list[int] = []

        def clock() -> float:
            readings.append(len(passes))
            return float(len(readings))

        session = vocal_analyzer_core.StreamingAnalyzer(
            json.dumps(run_config(RATE_HZ).to_dict()), clock=clock
        )
        packets = session.accept_samples(samples, sample_rate_hz=RATE_HZ, timestamp_s=0.0)
        latencies.append(
            [packet["status"]["analysis_latency_ms"] for packet in json.loads(packets)]
        )
        assert len(readings) == 200
        return any(
            after > before for before, after in zip(readings[::2], readings[1::2], strict=True)
        )

    assert observer_runs_during(attempt)
    assert all(call == [1.0] * 100 for call in latencies)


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


def test_offline_pitch_releases_the_interpreter() -> None:
    samples = _two_seconds_voiced().astype(np.float64)

    def attempt(passes: list[None]) -> bool:
        before = len(passes)
        frames = vocal_analyzer_core.track_pitch_viterbi(samples, RATE_HZ)
        assert len(frames) == 196
        return len(passes) > before

    assert observer_runs_during(attempt)
