"""HTTP requests complete while the server's live session analyzes a long frame.

The test sends one 2 s frame at 48 kHz with every live metric, the longest chunk the
rolling window accepts, and issues requests from the test thread for as long as the
binding's call lasts. If the call held the interpreter, no request could complete between
its start and its end, so the completions inside the call would span at most the instants
around it. Comparing that span with the call's own duration holds up under load, because
both slow down together.
"""

from __future__ import annotations

import time
from threading import Event
from types import SimpleNamespace

import numpy as np
import vocal_analyzer_core
from fastapi.testclient import TestClient

from vocal_analyzer.realtime import core_analyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.web.app import create_app

RATE_HZ = 48_000
METRICS = ("levels", "pitch", "rolling_pitch", "sibilants", "quality", "resonance")


def _two_seconds_voiced() -> bytes:
    t = np.arange(2 * RATE_HZ) / RATE_HZ
    samples = 0.35 * np.sin(2 * np.pi * 180.0 * t) + 0.12 * np.sin(2 * np.pi * 360.0 * t)
    return samples.astype("<f4").tobytes()


def test_requests_complete_while_a_long_frame_is_analyzed(monkeypatch) -> None:
    calls: list[tuple[float, float]] = []
    call_started = Event()
    call_ended = Event()

    class TimedBinding:
        """The binding's analyzer, recording when each call starts and ends."""

        def __init__(self, config_json: str) -> None:
            self._inner = vocal_analyzer_core.StreamingAnalyzer(config_json)

        def accept_samples(self, samples, **kwargs) -> str:
            call_started.set()
            started = time.perf_counter()
            packets = self._inner.accept_samples(samples, **kwargs)
            calls.append((started, time.perf_counter()))
            call_ended.set()
            return packets

    monkeypatch.setattr(
        core_analyzer, "vocal_analyzer_core", SimpleNamespace(StreamingAnalyzer=TimedBinding)
    )
    completions: list[float] = []

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        config = RealtimeConfig(sample_rate_hz=RATE_HZ, enabled_metrics=METRICS)
        websocket.send_json({"type": "start", "config": config.to_dict()})
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(_two_seconds_voiced())
        assert call_started.wait(timeout=5.0)
        while not call_ended.is_set():
            assert client.get("/api/v1/health").status_code == 200
            completions.append(time.perf_counter())
        packets = 0
        while packets < 100:
            message = websocket.receive_json()
            assert message["type"] == "packet_batch"
            packets += len(message["packets"])
        websocket.send_json({"type": "discard"})
        while websocket.receive_json()["type"] != "discarded":
            pass

    [(started, ended)] = calls
    inside = [moment for moment in completions if started < moment < ended]
    assert len(inside) >= 2
    assert inside[-1] - inside[0] > 0.25 * (ended - started)
