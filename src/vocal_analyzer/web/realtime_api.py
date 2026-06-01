"""Realtime WebSocket transport for local browser capture."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Mapping
from typing import Any, Final

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from vocal_analyzer.realtime.models import REALTIME_CONFIG_SCHEMA, RealtimeConfig
from vocal_analyzer.web.errors import CODE_VALIDATION_FAILED, ApiError
from vocal_analyzer.web.realtime_sessions import (
    ActiveRealtimeSessionLimitError,
    RealtimeSession,
    RealtimeSessionClosedError,
    RealtimeSessionDurationExceededError,
    RealtimeSessionManager,
)

realtime_router = APIRouter()
realtime_session_manager = RealtimeSessionManager()

REALTIME_WS_PATH: Final[str] = "/realtime/ws"
CODE_REALTIME_PROTOCOL = "realtime_protocol_error"
CODE_REALTIME_AUDIO_INVALID = "realtime_audio_invalid"
CODE_REALTIME_SESSION_LIMIT = "realtime_session_limit"

_PROFILE_KEYS: Final[frozenset[str]] = frozenset({"profile", "goal_profile"})
_CONTROL_TYPES: Final[frozenset[str]] = frozenset({"start", "stop", "discard"})


@realtime_router.websocket(REALTIME_WS_PATH)
async def realtime_websocket(websocket: WebSocket) -> None:
    """Stream browser PCM into the realtime analyzer and emit preview packets."""
    await websocket.accept()
    session: RealtimeSession | None = None
    sender_task: asyncio.Task[None] | None = None
    sender_stop = asyncio.Event()
    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            if "text" in message:
                should_close, session = await _handle_text_message(
                    websocket,
                    message.get("text") or "",
                    session,
                    sender_task,
                    sender_stop,
                )
                if session is not None and sender_task is None:
                    sender_task = asyncio.create_task(
                        _send_session_packets(websocket, session, sender_stop)
                    )
                if should_close:
                    return
                continue
            if "bytes" in message:
                if session is None:
                    await _send_error_and_close(
                        websocket,
                        CODE_REALTIME_PROTOCOL,
                        "Send a start message before streaming audio.",
                    )
                    return
                try:
                    session.enqueue_pcm(message.get("bytes") or b"")
                except (
                    RealtimeSessionClosedError,
                    RealtimeSessionDurationExceededError,
                    ValueError,
                ) as exc:
                    await _send_error_and_close(
                        websocket,
                        CODE_REALTIME_AUDIO_INVALID,
                        str(exc),
                    )
                    return
    except WebSocketDisconnect:
        return
    finally:
        sender_stop.set()
        if session is not None:
            session.close(discard=True)
        if sender_task is not None:
            sender_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await sender_task


async def _handle_text_message(
    websocket: WebSocket,
    text: str,
    session: RealtimeSession | None,
    sender_task: asyncio.Task[None] | None,
    sender_stop: asyncio.Event,
) -> tuple[bool, RealtimeSession | None]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        await _send_error_and_close(
            websocket,
            CODE_REALTIME_PROTOCOL,
            "Realtime control messages must be JSON objects.",
        )
        return True, session
    if not isinstance(payload, Mapping):
        await _send_error_and_close(
            websocket,
            CODE_REALTIME_PROTOCOL,
            "Realtime control messages must be JSON objects.",
        )
        return True, session

    message_type = payload.get("type")
    if message_type not in _CONTROL_TYPES:
        await _send_error_and_close(
            websocket,
            CODE_REALTIME_PROTOCOL,
            "Realtime control message type must be start, stop, or discard.",
        )
        return True, session

    if message_type == "start":
        if session is not None:
            await _send_error_and_close(
                websocket,
                CODE_REALTIME_PROTOCOL,
                "Realtime session has already started.",
            )
            return True, session
        try:
            session = realtime_session_manager.create_session(
                _config_from_start_message(payload)
            )
        except ValueError as exc:
            await _send_error_and_close(
                websocket,
                CODE_VALIDATION_FAILED,
                str(exc),
                details={"message_type": "start"},
            )
            return True, session
        except ActiveRealtimeSessionLimitError as exc:
            await _send_error_and_close(
                websocket,
                CODE_REALTIME_SESSION_LIMIT,
                str(exc),
                close_code=1013,
            )
            return True, session
        await websocket.send_json(
            {
                "type": "started",
                "config": session.config.to_dict(),
            }
        )
        return False, session

    if message_type == "discard":
        sender_stop.set()
        if session is not None:
            session.close(discard=True)
        if sender_task is not None:
            sender_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await sender_task
        await websocket.send_json({"type": "discarded"})
        await websocket.close(code=1000)
        return True, session

    sender_stop.set()
    if session is not None:
        session.close(discard=False)
    if sender_task is not None:
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(sender_task, timeout=2.0)
    await websocket.send_json({"type": "stopped"})
    await websocket.close(code=1000)
    return True, session


def _config_from_start_message(payload: Mapping[str, Any]) -> RealtimeConfig:
    raw_config = payload.get("config")
    if raw_config is None:
        raw_config = {
            key: value
            for key, value in payload.items()
            if key != "type" and key not in _PROFILE_KEYS
        }
    if not isinstance(raw_config, Mapping):
        raise ValueError("config must be an object")
    config_payload = {
        key: value
        for key, value in raw_config.items()
        if key not in _PROFILE_KEYS
    }
    config_payload.setdefault("schema_version", REALTIME_CONFIG_SCHEMA)
    return RealtimeConfig.from_dict(config_payload)


async def _send_session_packets(
    websocket: WebSocket,
    session: RealtimeSession,
    stop_event: asyncio.Event,
) -> None:
    while not stop_event.is_set() or session.has_pending_output:
        for packet in session.drain_packets():
            if websocket.client_state != WebSocketState.CONNECTED:
                return
            await websocket.send_json({"type": "packet", "packet": packet.to_dict()})
        error = session.error
        if error is not None:
            await _send_error_and_close(
                websocket,
                CODE_REALTIME_AUDIO_INVALID,
                f"Realtime analysis failed: {error}",
                close_code=1011,
            )
            return
        await asyncio.sleep(0.005)


async def _send_error_and_close(
    websocket: WebSocket,
    code: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
    close_code: int = 1008,
) -> None:
    if websocket.client_state == WebSocketState.CONNECTED:
        await websocket.send_json(
            {
                "type": "error",
                "error": ApiError(
                    code=code,
                    message=message,
                    status=400,
                    details=details,
                ).to_payload(),
            }
        )
        await websocket.close(code=close_code)
