"""Realtime WebSocket stress and cleanup coverage."""

from __future__ import annotations

import time
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import api, realtime_api
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.realtime_sessions import RealtimeSession, RealtimeSessionManager


class _BlockingAnalyzer:
    def __init__(self, config: RealtimeConfig, *, started: Event, release: Event) -> None:
        self._inner = StreamingAnalyzer(config)
        self._started = started
        self._release = release

    def accept_samples(self, *args, **kwargs):
        self._started.set()
        assert self._release.wait(timeout=2.0)
        return self._inner.accept_samples(*args, **kwargs)


def _pcm_frame(*, duration_s: float = 0.040) -> bytes:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=duration_s)
    return fixture.samples.astype("<f4").tobytes()


def _receive_until(websocket, message_type: str, *, timeout_s: float = 2.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while True:
        remaining_s = deadline - time.monotonic()
        if remaining_s <= 0:
            raise AssertionError(f"Timed out waiting for {message_type!r}")
        message = _receive_json_with_timeout(websocket, timeout_s=remaining_s)
        if message["type"] == message_type:
            return message
        assert message["type"] == "packet"


def _receive_json_with_timeout(websocket, *, timeout_s: float) -> dict:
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
        raise AssertionError("Timed out waiting for realtime WebSocket JSON.") from exc
    if ok:
        assert isinstance(value, dict)
        return value
    if isinstance(value, BaseException):
        raise value
    raise AssertionError(f"Realtime WebSocket receive failed: {value!r}")


def _wait_for_active_count(manager: RealtimeSessionManager, expected: int) -> None:
    # The slot releases only after RealtimeSession.close() joins its worker
    # thread (itself up to a 2s join), so allow generous margin under load to
    # avoid a flaky race with that join.
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if manager.active_count == expected:
            return
        time.sleep(0.01)
    assert manager.active_count == expected


def test_realtime_websocket_burst_reports_backpressure_status(monkeypatch) -> None:
    started = Event()
    release = Event()

    def factory(config: RealtimeConfig, **kwargs) -> RealtimeSession:
        return RealtimeSession(
            config,
            analyzer_factory=lambda inner_config: _BlockingAnalyzer(
                inner_config,
                started=started,
                release=release,
            ),
            max_queue_chunks=1,
            **kwargs,
        )

    manager = RealtimeSessionManager(session_factory=factory)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)

    try:
        with (
            TestClient(create_app()) as client,
            client.websocket_connect("/api/v1/realtime/ws") as websocket,
        ):
            websocket.send_json(
                {
                    "type": "start",
                    "config": RealtimeConfig(
                        sample_rate_hz=16_000,
                        enabled_metrics=("levels",),
                    ).to_dict(),
                }
            )
            assert websocket.receive_json()["type"] == "started"
            websocket.send_bytes(_pcm_frame())
            assert started.wait(timeout=1.0)

            for _ in range(8):
                websocket.send_bytes(_pcm_frame())
            release.set()

            packet = None
            for _ in range(8):
                message = _receive_until(websocket, "packet")
                candidate = message["packet"]
                if candidate["status"]["dropped_packets"] >= 1:
                    packet = candidate
                    break
            websocket.send_json({"type": "discard"})
            assert _receive_until(websocket, "discarded")["type"] == "discarded"

        assert packet is not None
        assert packet["status"]["dropped_packets"] >= 1
        assert "dropped_packets" in packet["status"]["reasons"]
        _wait_for_active_count(manager, 0)
    finally:
        release.set()


def test_realtime_websocket_rejects_invalid_binary_payload() -> None:
    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(sample_rate_hz=16_000).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(b"\x00")
        message = websocket.receive_json()

    assert message["type"] == "error"
    assert message["error"]["code"] == "realtime_audio_invalid"
    assert "float32" in message["error"]["message"]


def test_realtime_websocket_rejects_duplicate_start() -> None:
    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        start = {
            "type": "start",
            "config": RealtimeConfig(sample_rate_hz=16_000).to_dict(),
        }
        websocket.send_json(start)
        assert websocket.receive_json()["type"] == "started"
        websocket.send_json(start)
        message = websocket.receive_json()

    assert message["type"] == "error"
    assert message["error"]["code"] == "realtime_protocol_error"
    assert "already started" in message["error"]["message"]


def test_realtime_websocket_rejects_duplicate_start_after_sender_is_live() -> None:
    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        start = {
            "type": "start",
            "config": RealtimeConfig(sample_rate_hz=16_000).to_dict(),
        }
        websocket.send_json(start)
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(_pcm_frame())
        websocket.send_json(start)
        message = _receive_until(websocket, "error")

    assert message["error"]["code"] == "realtime_protocol_error"
    assert "already started" in message["error"]["message"]


def test_realtime_websocket_idle_timeout_releases_session_slot(monkeypatch) -> None:
    manager = RealtimeSessionManager(max_active_sessions=1)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)
    monkeypatch.setattr(realtime_api, "REALTIME_IDLE_TIMEOUT_S", 0.02)
    monkeypatch.setattr(realtime_api, "REALTIME_WALL_TIMEOUT_S", 5.0)
    config = RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))

    with TestClient(create_app()) as client:
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json({"type": "start", "config": config.to_dict()})
            assert websocket.receive_json()["type"] == "started"
            message = _receive_json_with_timeout(websocket, timeout_s=1.0)

        assert message["type"] == "error"
        assert message["error"]["code"] == "realtime_timeout"
        assert "timed out" in message["error"]["message"]
        _wait_for_active_count(manager, 0)

        with client.websocket_connect("/api/v1/realtime/ws") as replacement:
            replacement.send_json({"type": "start", "config": config.to_dict()})
            assert replacement.receive_json()["type"] == "started"
            replacement.send_json({"type": "discard"})
            assert _receive_until(replacement, "discarded")["type"] == "discarded"

    _wait_for_active_count(manager, 0)


def test_realtime_websocket_wall_timeout_releases_session_slot(monkeypatch) -> None:
    manager = RealtimeSessionManager(max_active_sessions=1)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)
    monkeypatch.setattr(realtime_api, "REALTIME_IDLE_TIMEOUT_S", 5.0)
    monkeypatch.setattr(realtime_api, "REALTIME_WALL_TIMEOUT_S", 0.05)

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(
                    sample_rate_hz=16_000,
                    enabled_metrics=("levels",),
                ).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        time.sleep(0.08)
        message = _receive_json_with_timeout(websocket, timeout_s=1.0)

    assert message["type"] == "error"
    assert message["error"]["code"] == "realtime_timeout"
    assert "duration exceeded" in message["error"]["message"]
    _wait_for_active_count(manager, 0)


def test_realtime_websocket_stop_without_start_is_graceful() -> None:
    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json({"type": "stop"})
        message = websocket.receive_json()

        assert message == {"type": "stopped"}
        with pytest.raises(WebSocketDisconnect):
            websocket.receive_json()


def test_realtime_disconnect_mid_stream_releases_session_slot(monkeypatch) -> None:
    manager = RealtimeSessionManager(max_active_sessions=1)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)

    with TestClient(create_app()) as client:
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json(
                {
                    "type": "start",
                    "config": RealtimeConfig(sample_rate_hz=16_000).to_dict(),
                }
            )
            assert websocket.receive_json()["type"] == "started"
            websocket.send_bytes(_pcm_frame())
            assert manager.active_count == 1
            websocket.close()

        _wait_for_active_count(manager, 0)


def test_realtime_sender_task_exit_releases_session_slot(monkeypatch) -> None:
    manager = RealtimeSessionManager(max_active_sessions=1)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)
    original_sender = realtime_api._send_session_packets
    sender_calls = 0

    async def finish_first_sender(*args, **kwargs) -> None:
        nonlocal sender_calls
        sender_calls += 1
        if sender_calls == 1:
            return
        await original_sender(*args, **kwargs)

    monkeypatch.setattr(realtime_api, "_send_session_packets", finish_first_sender)

    with TestClient(create_app()) as client:
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json(
                {
                    "type": "start",
                    "config": RealtimeConfig(sample_rate_hz=16_000).to_dict(),
                }
            )
            assert websocket.receive_json()["type"] == "started"
            _wait_for_active_count(manager, 0)
            assert sender_calls >= 1

        with client.websocket_connect("/api/v1/realtime/ws") as replacement:
            replacement.send_json(
                {
                    "type": "start",
                    "config": RealtimeConfig(sample_rate_hz=16_000).to_dict(),
                }
            )
            assert replacement.receive_json()["type"] == "started"
            replacement.send_json({"type": "discard"})
            assert _receive_until(replacement, "discarded")["type"] == "discarded"

    _wait_for_active_count(manager, 0)


def test_realtime_finalization_failure_discards_temp_audio(
    tmp_path: Path,
    monkeypatch,
) -> None:
    created_recorders: list[PcmRecorder] = []

    class RecordingPcmRecorder(PcmRecorder):
        def __init__(self, *args, **kwargs) -> None:
            kwargs["temp_dir"] = tmp_path
            super().__init__(*args, **kwargs)
            created_recorders.append(self)

    def fail_submit(*_args, **_kwargs) -> str:
        raise RuntimeError("submit failed")

    monkeypatch.setattr(realtime_api, "PcmRecorder", RecordingPcmRecorder)
    monkeypatch.setattr(api, "_job_store", JobStore(tmp_path / "jobs"))
    monkeypatch.setattr(
        api._executor,
        "submit",
        lambda *_args, **_kwargs: SimpleNamespace(result=lambda: None),
    )
    monkeypatch.setattr(realtime_api, "submit_analysis_job_from_audio", fail_submit)

    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.1)
    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(sample_rate_hz=16_000).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        websocket.send_json({"type": "stop"})
        message = _receive_until(websocket, "error")

    assert message["error"]["code"] == "audio_save_failed"
    assert created_recorders
    recorder = created_recorders[0]
    assert not recorder.raw_path.exists()
    assert recorder.finalized_path is None or not recorder.finalized_path.exists()
