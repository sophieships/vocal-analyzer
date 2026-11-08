"""Short realtime caps that time only the gap a test means to measure."""

from __future__ import annotations

import json
import time
from collections.abc import MutableMapping
from typing import Any

import pytest

from vocal_analyzer.web import realtime_api
from vocal_analyzer.web.realtime_sessions import DEFAULT_IDLE_TIMEOUT_S


def set_caps_after_first_frame(
    monkeypatch: pytest.MonkeyPatch, *, idle_limit_s: float, wall_limit_s: float
) -> None:
    """Set the realtime idle limit to ``idle_limit_s`` for the gaps after a take's
    first audio frame, and end the take ``wall_limit_s`` after that frame arrives.

    Between connect and the first frame the test is still starting the take, and a
    loaded host can stall those steps past a short limit. So the wait for ``start``
    keeps the server's start limit, the wait between ``started`` and the first
    frame keeps the default idle limit, and the session's wall cap keeps its
    default until the first frame. Every wait after it uses ``idle_limit_s`` through
    ``REALTIME_IDLE_TIMEOUT_S`` and a wall deadline of first frame plus
    ``wall_limit_s``; the server's own receive code decides which cap fired.
    """
    monkeypatch.setattr(realtime_api, "REALTIME_IDLE_TIMEOUT_S", idle_limit_s)
    receive = realtime_api.receive_realtime_message
    phase = "before_start"
    deadline_from_first_frame_s: float | None = None

    async def receive_timed_from_first_frame(
        websocket: Any, *, idle_timeout_s: float, wall_deadline_s: float, **kwargs: Any
    ) -> MutableMapping[str, Any]:
        nonlocal phase, deadline_from_first_frame_s
        if phase == "awaiting_first_frame":
            idle_timeout_s = DEFAULT_IDLE_TIMEOUT_S
        if deadline_from_first_frame_s is not None:
            wall_deadline_s = deadline_from_first_frame_s
        message = await receive(
            websocket, idle_timeout_s=idle_timeout_s, wall_deadline_s=wall_deadline_s, **kwargs
        )
        if phase == "before_start" and _is_start(message):
            phase = "awaiting_first_frame"
        elif phase == "awaiting_first_frame" and "bytes" in message:
            phase = "streaming"
            deadline_from_first_frame_s = time.monotonic() + wall_limit_s
        return message

    monkeypatch.setattr(realtime_api, "receive_realtime_message", receive_timed_from_first_frame)


def _is_start(message: MutableMapping[str, Any]) -> bool:
    return "text" in message and json.loads(message["text"]).get("type") == "start"
