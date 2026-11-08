"""Short realtime idle limits that time only the gap a test means to measure."""

from __future__ import annotations

import json
from collections.abc import MutableMapping
from typing import Any

import pytest

from vocal_analyzer.web import realtime_api
from vocal_analyzer.web.realtime_sessions import DEFAULT_IDLE_TIMEOUT_S


def set_idle_timeout_after_first_frame(monkeypatch: pytest.MonkeyPatch, limit_s: float) -> None:
    """Set the realtime idle limit to ``limit_s`` for the gaps after a take's first
    audio frame.

    Between ``started`` and the first frame the test is still sending, and a loaded
    host can stall that step past a short limit, so that one wait keeps the
    default limit. The wait for ``start`` and every wait after the first frame use
    the server's own timeouts, so the idle cap under test still comes from
    ``REALTIME_IDLE_TIMEOUT_S``.
    """
    monkeypatch.setattr(realtime_api, "REALTIME_IDLE_TIMEOUT_S", limit_s)
    receive = realtime_api.receive_realtime_message
    phase = "before_start"

    async def receive_with_first_frame_grace(
        websocket: Any, *, idle_timeout_s: float, **kwargs: Any
    ) -> MutableMapping[str, Any]:
        nonlocal phase
        if phase == "awaiting_first_frame":
            idle_timeout_s = DEFAULT_IDLE_TIMEOUT_S
        message = await receive(websocket, idle_timeout_s=idle_timeout_s, **kwargs)
        if phase == "before_start" and _is_start(message):
            phase = "awaiting_first_frame"
        elif phase == "awaiting_first_frame" and "bytes" in message:
            phase = "streaming"
        return message

    monkeypatch.setattr(realtime_api, "receive_realtime_message", receive_with_first_frame_grace)


def _is_start(message: MutableMapping[str, Any]) -> bool:
    return "text" in message and json.loads(message["text"]).get("type") == "start"
