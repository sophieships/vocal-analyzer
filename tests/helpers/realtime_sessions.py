"""Helpers for observing realtime session admission in tests."""

import time

from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.web.realtime_sessions import (
    ActiveRealtimeSessionLimitError,
    RealtimeSession,
    RealtimeSessionManager,
)


def open_replacement_session(
    manager: RealtimeSessionManager, *, timeout_s: float = 2.0
) -> RealtimeSession:
    config = RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            return manager.create_session(config)
        except ActiveRealtimeSessionLimitError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.005)
