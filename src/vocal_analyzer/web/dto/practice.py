"""DTOs for the lightweight practice-record endpoints."""

from __future__ import annotations

from pydantic import Field, model_validator

from vocal_analyzer.web.dto._base import BaseDTO


class PracticeRecordCreate(BaseDTO):
    """A practice-session summary submitted from the Practice surface.

    The server stamps the timestamp; the client supplies the small summary it
    computed from the live session.
    """

    duration_seconds: float = Field(ge=0)
    percent_in_target: float = Field(ge=0, le=100)
    # Client-minted, stable id for this recap so a retried Save (e.g. the POST
    # response was lost to a network blip) is idempotent: the store no-ops when
    # the id already exists instead of writing a duplicate row. Omitting it
    # keeps the legacy behaviour (server mints a fresh id per request).
    record_id: str | None = Field(default=None, max_length=64)
    # Free-form display label; intentionally not validated against the exercise
    # library — a stale/unknown label is harmless metadata, never an index key.
    exercise: str | None = None
    # The full analysis session saved from this take (a held realtime job the
    # user chose to keep). Not validated against the job store: the analysis
    # may still be queued when the record is written, and a later-deleted
    # session leaves a dangling id the UI treats as "no session".
    session_id: str | None = Field(default=None, max_length=64)
    median_pitch_hz: float | None = None
    median_dispersion_hz: float | None = None
    target_low: float | None = None
    target_high: float | None = None
    # Guided-session metadata, all optional and additive. Free practice omits
    # ``stage_kind``/``plan_id``; ``feedback_mode`` is sent for every take
    # (fading works in free practice too). ``self_rating`` is the recap's
    # ear-first 1-5 dot scale; the string fields are display/grouping metadata
    # not validated against a vocabulary here (a stale mode/stage/plan label is
    # harmless — never an index key).
    self_rating: int | None = Field(default=None, ge=1, le=5)
    feedback_mode: str | None = Field(default=None, max_length=32)
    stage_kind: str | None = Field(default=None, max_length=32)
    plan_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _check_target_band(self) -> PracticeRecordCreate:
        """The target band is an ordered, all-or-nothing pair (cf. AnalysisSettings)."""
        low, high = self.target_low, self.target_high
        if (low is None) != (high is None):
            raise ValueError("target_low and target_high must be provided together")
        if low is not None and high is not None and high <= low:
            raise ValueError("target_high must be greater than target_low")
        return self
