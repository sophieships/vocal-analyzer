"""How the live session's receive loop ends: a frame, an idle or duration timeout, or a sender
that finished first."""

from __future__ import annotations

import asyncio
import time

import pytest

from vocal_analyzer.web.realtime_streaming import (
    RealtimeReceiveTimeoutError,
    RealtimeSenderClosedError,
    receive_realtime_message,
)

FRAME = {"type": "websocket.receive", "bytes": b"\x00\x00"}


class SilentSocket:
    """A client that never sends; each receive waits until cancelled."""

    def __init__(self) -> None:
        self.cancelled = 0

    async def receive(self) -> dict:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        raise AssertionError("unreachable")


class SendingSocket:
    async def receive(self) -> dict:
        return FRAME


def _receive(socket, *, sender=None, idle_s: float = 0.01, wall_in_s: float = 60.0):
    return receive_realtime_message(
        socket,
        sender_task=sender,
        idle_timeout_s=idle_s,
        wall_deadline_s=time.monotonic() + wall_in_s,
    )


async def _never() -> None:
    await asyncio.Event().wait()


async def _finished() -> None:
    return None


def test_a_session_past_its_deadline_ends_before_receiving() -> None:
    with pytest.raises(RealtimeReceiveTimeoutError) as ended:
        asyncio.run(_receive(SendingSocket(), wall_in_s=-1.0))

    assert ended.value.kind == "duration"


@pytest.mark.parametrize("with_sender", [False, True])
def test_a_client_that_stops_sending_times_out_as_idle(with_sender: bool) -> None:
    async def scenario() -> SilentSocket:
        socket = SilentSocket()
        sender = asyncio.create_task(_never()) if with_sender else None
        try:
            with pytest.raises(RealtimeReceiveTimeoutError) as ended:
                await _receive(socket, sender=sender)
        finally:
            if sender is not None:
                sender.cancel()
        assert ended.value.kind == "idle"
        return socket

    assert asyncio.run(scenario()).cancelled == 1


@pytest.mark.parametrize("with_sender", [False, True])
def test_a_timeout_at_the_session_deadline_is_a_duration_timeout(with_sender: bool) -> None:
    async def scenario() -> str:
        sender = asyncio.create_task(_never()) if with_sender else None
        try:
            with pytest.raises(RealtimeReceiveTimeoutError) as ended:
                await _receive(SilentSocket(), sender=sender, idle_s=60.0, wall_in_s=0.01)
        finally:
            if sender is not None:
                sender.cancel()
        return ended.value.kind

    assert asyncio.run(scenario()) == "duration"


def test_a_frame_is_returned_while_the_sender_runs() -> None:
    async def scenario() -> dict:
        sender = asyncio.create_task(_never())
        try:
            return await _receive(SendingSocket(), sender=sender, idle_s=5.0)
        finally:
            sender.cancel()

    assert asyncio.run(scenario()) == FRAME


def test_a_sender_that_finished_ends_the_receive_and_cancels_it() -> None:
    async def scenario() -> SilentSocket:
        socket = SilentSocket()
        sender = asyncio.create_task(_finished())
        await sender
        with pytest.raises(RealtimeSenderClosedError):
            await _receive(socket, sender=sender, idle_s=5.0)
        return socket

    assert asyncio.run(scenario()).cancelled == 1
