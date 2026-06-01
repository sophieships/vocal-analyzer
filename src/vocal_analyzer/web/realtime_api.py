"""Realtime WebSocket transport for local browser capture."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Final

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import (
    REALTIME_CONFIG_SCHEMA,
    RealtimeConfig,
    RealtimePacket,
)
from vocal_analyzer.web.errors import CODE_VALIDATION_FAILED, ApiError

realtime_router = APIRouter()

REALTIME_WS_PATH: Final[str] = "/realtime/ws"
CODE_REALTIME_PROTOCOL = "realtime_protocol_error"
CODE_REALTIME_AUDIO_INVALID = "realtime_audio_invalid"

_PROFILE_KEYS: Final[frozenset[str]] = frozenset({"profile", "goal_profile"})
_CONTROL_TYPES: Final[frozenset[str]] = frozenset({"start", "stop", "discard"})


@realtime_router.websocket(REALTIME_WS_PATH)
async def realtime_websocket(websocket: WebSocket) -> None:
    """Stream browser PCM into the realtime analyzer and emit preview packets."""
    await websocket.accept()
    session: _InlineRealtimeSession | None = None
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
                    packets = session.accept_pcm(message.get("bytes") or b"")
                except ValueError as exc:
                    await _send_error_and_close(
                        websocket,
                        CODE_REALTIME_AUDIO_INVALID,
                        str(exc),
                    )
                    return
                for packet in packets:
                    await websocket.send_json(
                        {"type": "packet", "packet": packet.to_dict()}
                    )
    except WebSocketDisconnect:
        return


async def _handle_text_message(
    websocket: WebSocket,
    text: str,
    session: _InlineRealtimeSession | None,
) -> tuple[bool, _InlineRealtimeSession | None]:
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
            session = _InlineRealtimeSession(_config_from_start_message(payload))
        except ValueError as exc:
            await _send_error_and_close(
                websocket,
                CODE_VALIDATION_FAILED,
                str(exc),
                details={"message_type": "start"},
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
        await websocket.send_json({"type": "discarded"})
        await websocket.close(code=1000)
        return True, session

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


class _InlineRealtimeSession:
    """Minimal per-socket analyzer used before the queued session manager lands."""

    def __init__(self, config: RealtimeConfig) -> None:
        self.config = config
        self._analyzer = StreamingAnalyzer(config)
        self._sample_index = 0

    def accept_pcm(self, frame: bytes) -> list[RealtimePacket]:
        samples = _decode_float32_pcm(
            frame,
            channel_count=self.config.channel_count,
        )
        timestamp_s = self._sample_index / self.config.sample_rate_hz
        self._sample_index += len(samples)
        return self._analyzer.accept_samples(
            samples,
            sample_rate_hz=self.config.sample_rate_hz,
            timestamp_s=timestamp_s,
        )


def _decode_float32_pcm(frame: bytes, *, channel_count: int) -> np.ndarray:
    if not frame:
        raise ValueError("audio frame must not be empty")
    if len(frame) % np.dtype("<f4").itemsize:
        raise ValueError("audio frame must contain little-endian float32 PCM samples")
    samples = np.frombuffer(frame, dtype="<f4")
    if channel_count > 1:
        if len(samples) % channel_count:
            raise ValueError("audio frame sample count must align to channel_count")
        samples = samples.reshape(-1, channel_count).mean(axis=1)
    mono = np.asarray(samples, dtype=np.float32)
    if not np.all(np.isfinite(mono)):
        raise ValueError("audio frame samples must be finite")
    return mono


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
