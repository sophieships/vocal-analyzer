"""How the live session's receive loop ends: a frame, an idle or duration timeout, or a sender
that finished first.

Each case runs under its own 5 s limit, so a receive that no longer times out fails the case
with ``TimeoutError`` instead of hanging the run. Cancellation of the socket's receive is
checked inside the running loop, before ``asyncio.run`` cancels whatever is left pending.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from vocal_analyzer.web.realtime_streaming import (
    RealtimeReceiveTimeoutError,
    RealtimeSenderClosedError,
    receive_realtime_message,
)

CASE_LIMIT_S = 5.0


class SilentSocket:
    """A client that never sends; each receive waits until cancelled."""

    def __init__(self) -> None:
        self.calls = 0
        self.cancelled = 0

    async def receive(self) -> dict:
        self.calls += 1
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        raise AssertionError("unreachable")


class SendingSocket:
    """A client with one frame ready; it records the frames it handed out."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def receive(self) -> dict:
        frame = {"type": "websocket.receive", "bytes": b"\x00\x00"}
        self.sent.append(frame)
        return frame


async def _receive(socket, *, sender=None, idle_s: float = 0.01, wall_in_s: float = 60.0):
    return await asyncio.wait_for(
        receive_realtime_message(
            socket,
            sender_task=sender,
            idle_timeout_s=idle_s,
            wall_deadline_s=time.monotonic() + wall_in_s,
        ),
        timeout=CASE_LIMIT_S,
    )


async def _never() -> None:
    await asyncio.Event().wait()


async def _finished() -> None:
    return None


def test_a_session_past_its_deadline_ends_before_receiving() -> None:
    socket = SendingSocket()
    with pytest.raises(RealtimeReceiveTimeoutError) as ended:
        asyncio.run(_receive(socket, wall_in_s=-1.0))

    assert ended.value.kind == "duration"
    assert socket.sent == []


@pytest.mark.parametrize("with_sender", [False, True])
def test_a_client_that_stops_sending_times_out_as_idle(with_sender: bool) -> None:
    async def scenario() -> None:
        socket = SilentSocket()
        sender = asyncio.create_task(_never()) if with_sender else None
        try:
            with pytest.raises(RealtimeReceiveTimeoutError) as ended:
                await _receive(socket, sender=sender)
            assert ended.value.kind == "idle"
            assert (socket.calls, socket.cancelled) == (1, 1)
        finally:
            if sender is not None:
                sender.cancel()

    asyncio.run(scenario())


@pytest.mark.parametrize("with_sender", [False, True])
def test_a_timeout_at_the_session_deadline_is_a_duration_timeout(with_sender: bool) -> None:
    async def scenario() -> None:
        socket = SilentSocket()
        sender = asyncio.create_task(_never()) if with_sender else None
        try:
            with pytest.raises(RealtimeReceiveTimeoutError) as ended:
                await _receive(socket, sender=sender, idle_s=60.0, wall_in_s=0.05)
            assert ended.value.kind == "duration"
            assert (socket.calls, socket.cancelled) == (1, 1)
        finally:
            if sender is not None:
                sender.cancel()

    asyncio.run(scenario())


def test_a_frame_is_returned_while_the_sender_runs() -> None:
    async def scenario() -> None:
        socket = SendingSocket()
        sender = asyncio.create_task(_never())
        try:
            frame = await _receive(socket, sender=sender, idle_s=5.0)
        finally:
            sender.cancel()
        assert len(socket.sent) == 1
        assert frame is socket.sent[0]

    asyncio.run(scenario())


def test_a_sender_that_finished_ends_the_receive_and_cancels_it() -> None:
    async def scenario() -> None:
        socket = SilentSocket()
        sender = asyncio.create_task(_finished())
        await sender
        with pytest.raises(RealtimeSenderClosedError):
            await _receive(socket, sender=sender, idle_s=5.0)
        assert socket.cancelled == 1

    asyncio.run(scenario())
