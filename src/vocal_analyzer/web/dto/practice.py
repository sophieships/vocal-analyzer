"""DTOs for the lightweight practice-record endpoints."""

from __future__ import annotations

from pydantic import Field

from vocal_analyzer.web.dto._base import BaseDTO


class PracticeRecordCreate(BaseDTO):
    """A practice-session summary submitted from the Practice surface.

    The server stamps the timestamp; the client supplies the small summary it
    computed from the live session.
    """

    duration_seconds: float = Field(ge=0)
    percent_in_target: float = Field(ge=0, le=100)
    exercise: str | None = None
    median_pitch_hz: float | None = None
    median_dispersion_hz: float | None = None
    target_low: float | None = None
    target_high: float | None = None
