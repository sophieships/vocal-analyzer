"""HTTP requests complete while the server's live session analyzes a frame.

The session's analyzer is held inside its call until a health request sent during that
call has completed, then analyzes one 2 s frame at 48 kHz with every live metric. If the
call ran on the event loop that serves requests, the request could not complete and the
call would give up waiting. The binding's own release of the interpreter during the
analysis is checked in ``tests/test_rust_core/test_analyzer_detach.py``.
"""

from __future__ import annotations

import threading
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
    call_started = threading.Event()
    request_completed = threading.Event()
    released: list[bool] = []

    class GatedBinding:
        """The binding's analyzer, whose call first waits for a request to complete."""

        def __init__(self, config_json: str) -> None:
            self._inner = vocal_analyzer_core.StreamingAnalyzer(config_json)

        def accept_samples(self, samples, **kwargs) -> str:
            call_started.set()
            released.append(request_completed.wait(timeout=30.0))
            return self._inner.accept_samples(samples, **kwargs)

    monkeypatch.setattr(
        core_analyzer, "vocal_analyzer_core", SimpleNamespace(StreamingAnalyzer=GatedBinding)
    )

    threads_before = set(threading.enumerate())
    try:
        with (
            TestClient(create_app()) as client,
            client.websocket_connect("/api/v1/realtime/ws") as websocket,
        ):
            try:
                config = RealtimeConfig(sample_rate_hz=RATE_HZ, enabled_metrics=METRICS)
                websocket.send_json({"type": "start", "config": config.to_dict()})
                assert websocket.receive_json()["type"] == "started"
                websocket.send_bytes(_two_seconds_voiced())
                assert call_started.wait(timeout=5.0)
                assert client.get("/api/v1/health").status_code == 200
                request_completed.set()
                packets = 0
                while packets < 100:
                    message = websocket.receive_json()
                    assert message["type"] == "packet_batch"
                    packets += len(message["packets"])
                websocket.send_json({"type": "discard"})
                while websocket.receive_json()["type"] != "discarded":
                    pass
            finally:
                # A failed assertion leaves the call waiting; release it while the server
                # still runs, so the session closes when the socket does.
                request_completed.set()
    finally:
        # Wait for the session's threads, so a failed test leaves none running.
        for thread in set(threading.enumerate()) - threads_before:
            if thread.name.startswith("realtime-"):
                thread.join(timeout=30.0)

    assert released == [True]
