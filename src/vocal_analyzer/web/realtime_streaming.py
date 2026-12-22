"""The realtime socket's two concurrent loops: receiving client frames under the
idle and wall deadlines, and sending preview packets."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import MutableMapping
from typing import Any

from anyio import BrokenResourceError, ClosedResourceError
from fastapi import WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from vocal_analyzer.realtime.models import REALTIME_PACKET_BATCH_TYPE
from vocal_analyzer.web.realtime_sessions import (
    RealtimeSession,
)

logger = logging.getLogger(__name__)
REALTIME_WRITE_TIMEOUT_S = 2.0
WEBSOCKET_WRITE_ERRORS = (
    BrokenResourceError,
    ClosedResourceError,
    RuntimeError,
    WebSocketDisconnect,
    OSError,
)


async def send_realtime_json(
    websocket: WebSocket, payload: dict[str, Any], *, wall_deadline_s: float | None = None
) -> None:
    timeout_s = REALTIME_WRITE_TIMEOUT_S
    if wall_deadline_s is not None:
        timeout_s = min(timeout_s, wall_deadline_s - time.monotonic())
    async with asyncio.timeout(max(0.0, timeout_s)):
        await websocket.send_json(payload)


async def close_realtime_socket(websocket: WebSocket, *, code: int) -> None:
    with contextlib.suppress(*WEBSOCKET_WRITE_ERRORS):
        async with asyncio.timeout(REALTIME_WRITE_TIMEOUT_S):
            await websocket.close(code=code)


class RealtimeReceiveTimeoutError(RuntimeError):
    """Raised when a realtime WebSocket receive deadline expires.

    ``kind`` is ``"duration"`` for the absolute session/wall cap and ``"idle"``
    when the client simply stopped sending audio; callers use it to label the
    finalized session.
    """

    def __init__(self, message: str, *, kind: str) -> None:
        super().__init__(message)
        self.kind = kind


class RealtimeSenderClosedError(RuntimeError):
    """Raised when the realtime packet sender finishes before a receive."""


async def receive_realtime_message(
    websocket: WebSocket,
    *,
    sender_task: asyncio.Task[None] | None = None,
    idle_timeout_s: float,
    wall_deadline_s: float,
) -> MutableMapping[str, Any]:
    remaining_wall_s = wall_deadline_s - time.monotonic()
    if remaining_wall_s <= 0:
        raise RealtimeReceiveTimeoutError("Realtime session duration exceeded.", kind="duration")
    timeout_s = min(idle_timeout_s, remaining_wall_s)
    if sender_task is None:
        try:
            async with asyncio.timeout(timeout_s):
                return await websocket.receive()
        except TimeoutError as exc:
            if time.monotonic() >= wall_deadline_s:
                raise RealtimeReceiveTimeoutError(
                    "Realtime session duration exceeded.", kind="duration"
                ) from exc
            raise RealtimeReceiveTimeoutError(
                "Realtime session timed out waiting for audio.", kind="idle"
            ) from exc

    receive_task = asyncio.create_task(websocket.receive())
    try:
        done, _pending = await asyncio.wait(
            {receive_task, sender_task},
            timeout=timeout_s,
            return_when=asyncio.FIRST_COMPLETED,
        )
    except BaseException:
        receive_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await receive_task
        raise

    if not done:
        receive_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await receive_task
        if time.monotonic() >= wall_deadline_s:
            raise RealtimeReceiveTimeoutError(
                "Realtime session duration exceeded.", kind="duration"
            )
        raise RealtimeReceiveTimeoutError(
            "Realtime session timed out waiting for audio.", kind="idle"
        )
    if receive_task in done:
        # A frame that arrived as the sender ended is still part of the take;
        # the next receive reports the ended sender.
        return receive_task.result()
    if sender_task in done:
        if not receive_task.done():
            receive_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await receive_task
        raise RealtimeSenderClosedError
    return receive_task.result()


async def send_session_packets(
    websocket: WebSocket,
    session: RealtimeSession,
    stop_event: asyncio.Event,
) -> None:
    while not stop_event.is_set() or session.has_pending_output:
        # One send per drain: a frame per packet meant one WebSocket write per
        # packet. At steady state a 5 ms poll finds 0-1 packets, so the win is
        # bursts — whenever the worker enqueues several packets between polls
        # (startup, backpressure recovery, a slow reader), they now ride a
        # single ``packet_batch`` frame instead of N writes, with identical
        # wire data. The client fans the batch back out to per-packet
        # ``onPacket`` callbacks.
        packets = session.drain_packets()
        if packets:
            if websocket.application_state != WebSocketState.CONNECTED:
                return
            try:
                await send_realtime_json(
                    websocket,
                    {
                        "type": REALTIME_PACKET_BATCH_TYPE,
                        "packets": [packet.to_dict() for packet in packets],
                    },
                )
            except TimeoutError:
                raise  # The receive loop will finalize the captured audio.
            except WEBSOCKET_WRITE_ERRORS:
                return
        if session.error is not None:
            # The receive loop sees this task end and finalizes the take.
            return
        await asyncio.sleep(0.005)
