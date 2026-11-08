"""The realtime socket's send helpers stay quiet when the peer is already gone."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from starlette.websockets import WebSocketState

from vocal_analyzer.web import realtime_api, realtime_connection, realtime_finalize


def test_finish_sender_task_cancels_after_timeout() -> None:
    async def run() -> None:
        cancelled = False

        async def stubborn_sender() -> None:
            nonlocal cancelled
            try:
                await asyncio.sleep(10)
            finally:
                cancelled = True

        task = asyncio.create_task(stubborn_sender())
        await realtime_connection.finish_sender_task(task, timeout_s=0.001)

        assert task.done()
        assert cancelled is True

    asyncio.run(run())


def test_finish_sender_task_swallows_post_cancel_failure() -> None:
    async def run() -> None:
        async def stubborn_sender() -> None:
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError as exc:
                raise RuntimeError("cleanup exploded") from exc

        task = asyncio.create_task(stubborn_sender())
        await realtime_connection.finish_sender_task(task, timeout_s=0.001)

        assert task.done()

    asyncio.run(run())


def test_send_error_and_close_swallows_send_after_close_runtime() -> None:
    class SendAfterCloseWebSocket:
        application_state = WebSocketState.CONNECTED

        async def send_json(self, _payload: dict) -> None:
            raise RuntimeError("Cannot call send once a close message has been sent")

        async def close(self, *, code: int) -> None:
            raise AssertionError(f"close should not run after send failed: {code}")

    asyncio.run(
        realtime_finalize.send_error_and_close(
            SendAfterCloseWebSocket(),  # type: ignore[arg-type]
            realtime_api.CODE_REALTIME_PROTOCOL,
            "duplicate close",
        )
    )


def test_send_error_and_close_swallows_close_after_peer_disconnect() -> None:
    class CloseAfterDisconnectWebSocket:
        application_state = WebSocketState.CONNECTED

        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def send_json(self, payload: dict) -> None:
            self.sent.append(payload)

        async def close(self, *, code: int) -> None:
            raise RuntimeError(f"already closed: {code}")

    websocket = CloseAfterDisconnectWebSocket()

    asyncio.run(
        realtime_finalize.send_error_and_close(
            websocket,  # type: ignore[arg-type]
            realtime_api.CODE_REALTIME_PROTOCOL,
            "close race",
        )
    )

    assert websocket.sent[0]["type"] == "error"


def test_finalize_and_send_stop_skips_stopped_frame_when_socket_already_closed(
    monkeypatch,
) -> None:
    """If the socket closed during the drain, submit the job but send no frame."""
    monkeypatch.setattr(realtime_finalize, "_finalize_and_submit", lambda *_a, **_k: "job123")

    sends: list[object] = []

    class AlreadyClosedWebSocket:
        application_state = WebSocketState.DISCONNECTED

        async def send_json(self, payload: dict) -> None:
            sends.append(payload)

        async def close(self, *, code: int) -> None:
            sends.append(("close", code))

    class _FakeSession:
        def close(self, *, discard: bool) -> None:
            del discard

    class _NoopWriter:
        async def flush_and_join(self) -> None:
            return

        def cancel(self) -> None:
            return

        async def aclose(self) -> None:
            return

    connection = realtime_connection.RealtimeConnection(
        session=_FakeSession(),  # type: ignore[arg-type]
        recorder=SimpleNamespace(),  # type: ignore[arg-type]
        writer=_NoopWriter(),  # type: ignore[arg-type]
        settings=SimpleNamespace(),  # type: ignore[arg-type]
    )

    asyncio.run(
        realtime_finalize.finalize_and_send_stop(
            AlreadyClosedWebSocket(),  # type: ignore[arg-type]
            connection,
            None,
            asyncio.Event(),
        )
    )

    assert connection.final_audio_submitted is True
    assert sends == []
