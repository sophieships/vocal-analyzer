"""A live analysis failure on the installed app ends the take the way a microphone
disconnect does: the audio captured so far is kept, and under one second nothing is."""

from __future__ import annotations

import time
import wave
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime, realtime_api
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.realtime_sessions import RealtimeSession, RealtimeSessionManager

_RATE = 16_000
_FRAME_S = 0.1


class _AnalyzerFailingAt:
    """Raise on the chunk that starts at ``fail_at_s``, once the session has received
    ``wait_for_samples``, so the frames sent after the failure point are known to be in."""

    def __init__(self, fail_at_s: float, session_box: list[RealtimeSession], wait_for_samples: int):
        self._fail_at_s = fail_at_s
        self._session_box = session_box
        self._wait_for_samples = wait_for_samples

    def accept_samples(self, _samples, *, sample_rate_hz: int, timestamp_s: float) -> list:
        if timestamp_s + 1e-9 < self._fail_at_s:
            return []
        deadline = time.monotonic() + 5.0
        while self._session_box[0].stats().received_samples < self._wait_for_samples:
            if time.monotonic() > deadline:
                break
            time.sleep(0.005)
        raise RuntimeError("analyzer exploded")


def _install_failing_session(monkeypatch, *, fail_at_s: float, total_samples: int) -> None:
    session_box: list[RealtimeSession] = []

    def factory(config: RealtimeConfig, **kwargs) -> RealtimeSession:
        session = RealtimeSession(
            config,
            analyzer_factory=lambda _config: _AnalyzerFailingAt(
                fail_at_s, session_box, total_samples
            ),
            **kwargs,
        )
        session_box.append(session)
        return session

    monkeypatch.setattr(
        realtime_api, "realtime_session_manager", RealtimeSessionManager(session_factory=factory)
    )


def _install_store(tmp_path: Path, monkeypatch) -> JobStore:
    store = JobStore(tmp_path / "jobs")
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    monkeypatch.setattr(
        analysis_runtime._executor,
        "submit",
        lambda *_args, **_kwargs: SimpleNamespace(result=lambda: None),
    )
    return store


def _stream(websocket, duration_s: float, *, hold: bool) -> None:
    start: dict = {
        "type": "start",
        "config": RealtimeConfig(sample_rate_hz=_RATE, enabled_metrics=("levels",)).to_dict(),
    }
    if hold:
        start["finalize"] = {"mode": "hold", "label": "Free practice"}
    websocket.send_json(start)
    assert websocket.receive_json()["type"] == "started"
    samples = sine_wave(sample_rate_hz=_RATE, duration_s=duration_s).samples
    frame = round(_RATE * _FRAME_S)
    for offset in range(0, len(samples), frame):
        websocket.send_bytes(samples[offset : offset + frame].astype("<f4").tobytes())


def _control_frames(websocket) -> list[dict]:
    frames: list[dict] = []
    while True:
        message = websocket.receive_json()
        if message["type"] == "packet_batch":
            continue
        frames.append(message)
        if message["type"] in {"stopped", "error"}:
            return frames


def test_analysis_failure_after_two_seconds_keeps_the_held_take(tmp_path, monkeypatch) -> None:
    store = _install_store(tmp_path, monkeypatch)
    # 3 s streamed; the analyzer fails on the chunk at 2 s, after all 3 s arrived.
    _install_failing_session(monkeypatch, fail_at_s=2.0, total_samples=48_000)

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        _stream(websocket, 3.0, hold=True)
        frames = _control_frames(websocket)

    assert [frame["type"] for frame in frames] == ["interrupted", "stopped"]
    assert frames[0]["error"]["code"] == "realtime_audio_invalid"
    assert frames[0]["error"]["message"] == "Live analysis stopped: analyzer exploded."
    assert frames[1]["held"] is True
    assert frames[1]["reason"] == "analysis_failed"
    job = store.get(frames[1]["job_id"])
    assert job is not None
    assert job.status == "held"
    audio_path = store.resolve_audio_path(job.id, job.audio_path)
    assert audio_path is not None
    with wave.open(str(audio_path), "rb") as wav:
        assert wav.getnframes() == 48_000


def test_analysis_failure_under_one_second_keeps_nothing(tmp_path, monkeypatch) -> None:
    store = _install_store(tmp_path, monkeypatch)
    _install_failing_session(monkeypatch, fail_at_s=0.5, total_samples=9_600)

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        _stream(websocket, 0.5, hold=True)
        # The analyzer fails on the first chunk at or past 0.5 s: send one more frame.
        websocket.send_bytes(
            sine_wave(sample_rate_hz=_RATE, duration_s=_FRAME_S).samples.astype("<f4").tobytes()
        )
        frames = _control_frames(websocket)

    assert frames == [
        {
            "type": "error",
            "error": {
                "code": "realtime_audio_invalid",
                "message": (
                    "Live analysis stopped. Less than one second was recorded, so nothing was kept."
                ),
                "error": (
                    "Live analysis stopped. Less than one second was recorded, so nothing was kept."
                ),
            },
        }
    ]
    assert store.list() == ([], None)
