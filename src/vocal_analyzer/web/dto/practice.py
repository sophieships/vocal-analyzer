"""DTOs for the lightweight practice-record endpoints."""

from __future__ import annotations

from pydantic import ConfigDict, Field, model_validator

from vocal_analyzer.web.dto._base import BaseDTO
from vocal_analyzer.web.practice_records import PracticeRecord

_TARGET_BAND_FIELDS = ("target_low", "target_high", "percent_in_target")


class PracticeRecordView(BaseDTO):
    id: str
    timestamp: str
    duration_seconds: float
    percent_in_target: float | None
    exercise: str | None
    exercise_id: str | None
    exercise_adherence: float | None
    dispersion_estimator: str | None
    retention_dropped_count: int
    median_pitch_hz: float | None
    median_dispersion_hz: float | None
    target_low: float | None
    target_high: float | None
    session_id: str | None
    self_rating: int | None
    feedback_mode: str | None
    stage_kind: str | None
    plan_id: str | None

    @classmethod
    def from_domain(cls, record: PracticeRecord) -> PracticeRecordView:
        return cls(
            id=record.id,
            timestamp=record.timestamp,
            duration_seconds=record.duration_seconds,
            percent_in_target=record.percent_in_target,
            exercise=record.exercise,
            exercise_id=record.exercise_id,
            exercise_adherence=record.exercise_adherence,
            dispersion_estimator=record.dispersion_estimator,
            retention_dropped_count=record.retention_dropped_count,

            median_pitch_hz=record.median_pitch_hz,
            median_dispersion_hz=record.median_dispersion_hz,
            target_low=record.target_low,
            target_high=record.target_high,
            session_id=record.session_id,
            self_rating=record.self_rating,
            feedback_mode=record.feedback_mode,
            stage_kind=record.stage_kind,
            plan_id=record.plan_id,
        )


class PracticeRecordList(BaseDTO):
    items: tuple[PracticeRecordView, ...]


class PracticeRecordCreate(BaseDTO):
    """A practice-session summary submitted from the Practice surface.

    The server stamps the timestamp; the client supplies the small summary it
    computed from the live session.
    """

    # The all-or-nothing part of _check_target_band, in the JSON schema so the
    # browser's generated validator enforces it. JSON Schema cannot compare two
    # fields, so target_high > target_low is checked only by the validator.
    model_config = ConfigDict(
        json_schema_extra={
            "anyOf": [
                {
                    "properties": {field: {"type": "number"} for field in _TARGET_BAND_FIELDS},
                    "required": list(_TARGET_BAND_FIELDS),
                },
                {"properties": {field: {"type": "null"} for field in _TARGET_BAND_FIELDS}},
            ]
        }
    )

    duration_seconds: float = Field(ge=0)
    # None when the take was practiced with no pitch band targeted (a
    # tracking-only profile has nothing to score against; a fabricated 0%
    # would read as a terrible take on Home). Present on every banded take.
    percent_in_target: float | None = Field(default=None, ge=0, le=100)
    # Client-minted, stable id for this recap so a retried Save (e.g. the POST
    # response was lost to a network blip) is idempotent: the store no-ops when
    # the id already exists instead of writing a duplicate row. Omitting it
    # keeps the legacy behaviour (server mints a fresh id per request).
    record_id: str | None = Field(default=None, max_length=64)
    # Free-form display label; intentionally not validated against the exercise
    # library — a stale/unknown label is harmless metadata, never an index key.
    exercise: str | None = None
    exercise_id: str | None = Field(default=None, max_length=64)
    exercise_adherence: float | None = Field(default=None, ge=0, le=100)
    dispersion_estimator: str | None = Field(default=None, max_length=64)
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
        """The target band is an ordered, all-or-nothing pair (cf. AnalysisSettings),
        and the in-band percentage exists exactly when a band does: a band-less
        take has nothing to score against, and a banded take always carries its
        score (an empty banded take reads 0, never null). Uncoupled writes were
        accepted before, contradicting the field's documented contract."""
        low, high = self.target_low, self.target_high
        if (low is None) != (high is None):
            raise ValueError("target_low and target_high must be provided together")
        if low is not None and high is not None and high <= low:
            raise ValueError("target_high must be greater than target_low")
        if (self.percent_in_target is None) != (low is None):
            raise ValueError("percent_in_target and the target band must be provided together")
        return self
