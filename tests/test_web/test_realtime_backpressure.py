"""Realtime WebSocket stress and cleanup coverage."""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime, realtime_api, realtime_connection
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.realtime_sessions import RealtimeSession, RealtimeSessionManager


class _BlockingAnalyzer:
    def __init__(self, config: RealtimeConfig, *, started: Event, release: Event) -> None:
        self._inner = CoreStreamingAnalyzer(config)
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
        assert message["type"] == "packet_batch"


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
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if manager.active_count == expected:
            return
        time.sleep(0.01)
    assert manager.active_count == expected


def test_realtime_websocket_burst_reports_backpressure_status(monkeypatch) -> None:
    """Nine 640-sample frames reach a one-chunk queue while the worker holds the first.

    The second waits in the queue and each of the other seven evicts the one before it:
    7 chunks and 7 * 640 = 4,480 samples dropped, which every packet after reports.
    """
    started = Event()
    release = Event()
    sessions: list[RealtimeSession] = []

    def factory(config: RealtimeConfig, **kwargs) -> RealtimeSession:
        session = RealtimeSession(
            config,
            analyzer_factory=lambda inner_config: _BlockingAnalyzer(
                inner_config,
                started=started,
                release=release,
            ),
            max_queue_chunks=1,
            **kwargs,
        )
        sessions.append(session)
        return session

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
            deadline = time.monotonic() + 2.0
            while sessions[0].stats().received_samples < 9 * 640 and time.monotonic() < deadline:
                time.sleep(0.005)
            release.set()

            packet = None
            for _ in range(8):
                message = _receive_until(websocket, "packet_batch")
                for candidate in message["packets"]:
                    if candidate["status"]["dropped_packets"] >= 1:
                        packet = candidate
                        break
                if packet is not None:
                    break
            websocket.send_json({"type": "discard"})
            assert _receive_until(websocket, "discarded")["type"] == "discarded"

        assert packet is not None
        assert packet["status"]["dropped_packets"] == 7
        assert packet["status"]["dropped_samples"] == 4480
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

        # The replacement only proves the slot is free, so its own steps get
        # a limit no loaded host stalls past.
        monkeypatch.setattr(realtime_api, "REALTIME_IDLE_TIMEOUT_S", 5.0)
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
        # Poll on a monotonic deadline (like the rest of this file) instead of a
        # fixed sleep timed to the 0.05 s wall timeout: the server pushes the
        # timeout error asynchronously, so we wait for it to arrive rather than
        # guessing how long that takes.
        message = _receive_until(websocket, "error", timeout_s=1.0)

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


def test_drain_disconnect_cleanup_releases_slot_on_cancellation(monkeypatch) -> None:
    """Cancelling teardown mid-await must still release the slot via the thread.

    Deterministic unit guard for the cancelled-disconnect fix: the end-to-end
    disconnect test only reproduces the leak probabilistically (it depends on the
    cancellation landing before ``to_thread`` dispatches). Here ``_discard_connection``
    is patched to block, so cancelling the task always raises ``CancelledError``
    at the await and exercises the detached-thread fallback.
    """

    async def never_returns(_connection: object) -> None:
        await asyncio.sleep(3600)

    monkeypatch.setattr(realtime_connection, "discard_connection", never_returns)

    writer_cancels: list[bool] = []

    async def run() -> RealtimeSessionManager:
        manager = RealtimeSessionManager(max_active_sessions=1)
        session = manager.create_session(RealtimeConfig(sample_rate_hz=16_000))
        assert manager.active_count == 1
        connection = realtime_connection.RealtimeConnection(
            session=session,
            recorder=SimpleNamespace(),  # type: ignore[arg-type]
            writer=SimpleNamespace(  # type: ignore[arg-type]
                cancel=lambda: writer_cancels.append(True),
            ),
            settings=SimpleNamespace(),  # type: ignore[arg-type]
            final_audio_submitted=True,
        )
        task = asyncio.ensure_future(realtime_connection.drain_disconnect_cleanup(connection, None))
        await asyncio.sleep(0.05)  # let the task park at the patched await
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return manager

    manager = asyncio.run(run())

    for thread in threading.enumerate():
        if thread.name == "realtime-teardown":
            thread.join(timeout=2.0)
    _wait_for_active_count(manager, 0)
    # The loop-owned writer task must be cancelled from the loop thread before
    # the detached teardown thread takes over (it cannot touch asyncio objects).
    assert writer_cancels == [True]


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
    original_sender = realtime_api.send_session_packets
    sender_calls = 0

    async def finish_first_sender(*args, **kwargs) -> None:
        nonlocal sender_calls
        sender_calls += 1
        if sender_calls == 1:
            return
        await original_sender(*args, **kwargs)

    monkeypatch.setattr(realtime_api, "send_session_packets", finish_first_sender)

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
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path / "jobs"))
    monkeypatch.setattr(
        analysis_runtime._executor,
        "submit",
        lambda *_args, **_kwargs: SimpleNamespace(result=lambda: None),
    )
    monkeypatch.setattr(analysis_runtime, "submit_analysis_job_from_audio", fail_submit)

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
