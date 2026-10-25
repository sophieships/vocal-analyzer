"""DTOs for the lightweight practice-record endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import ConfigDict, Field, StrictBool, model_validator

from vocal_analyzer.exercises.models import ErrorUnit
from vocal_analyzer.web.dto._base import BaseDTO
from vocal_analyzer.web.dto.take_context import RecordId, TakeContextView
from vocal_analyzer.web.practice_record import PracticeRecord, check_practice_details

_TARGET_BAND_FIELDS = ("target_low", "target_high", "percent_in_target")


_CHAIN_TYPES = {"chain_vowel": "string", "chain_index": "integer", "chain_step": "integer"}
_DETAILS_SCHEMA: dict[str, Any] = {
    "allOf": [
        {
            "anyOf": [
                {
                    "properties": {key: {"type": kind} for key, kind in _CHAIN_TYPES.items()},
                    "required": list(_CHAIN_TYPES),
                },
                {"properties": {key: {"type": "null"} for key in _CHAIN_TYPES}},
            ]
        },
        *(
            {
                "if": {"properties": {key: {"type": "number"}}, "required": [key]},
                "then": {
                    "properties": {"error_unit": {"enum": ["cents", "hz"]}},
                    "required": ["error_unit"],
                },
            }
            for key in ("median_offset", "offset_iqr")
        ),
    ]
}


class SegmentScoreView(BaseDTO):
    model_config = ConfigDict(allow_inf_nan=False)
    segment_id: str = Field(min_length=1, max_length=32)
    percent_within: float | None = Field(ge=0, le=100)
    median_offset: float | None
    offset_iqr: float | None = Field(ge=0)
    scored_seconds: float = Field(ge=0)
    goal_dwell_s: float | None = Field(ge=0)
    error_unit: ErrorUnit
    eligible: StrictBool
    reason: str | None


class PracticeRecordDetails(BaseDTO):
    model_config = ConfigDict(allow_inf_nan=False, json_schema_extra=_DETAILS_SCHEMA)
    error_unit: ErrorUnit | None = None
    median_offset: float | None = None
    offset_iqr: float | None = Field(default=None, ge=0)
    scored_seconds: float | None = Field(default=None, ge=0)
    segment_scores: tuple[SegmentScoreView, ...] | None = Field(default=None, max_length=8)
    phrase_text: str | None = Field(default=None, max_length=500)
    chain_vowel: str | None = Field(default=None, min_length=1, max_length=16)
    chain_index: int | None = Field(default=None, ge=1, strict=True)
    chain_step: int | None = Field(default=None, ge=1, le=5, strict=True)
    context: TakeContextView | None = None

    @model_validator(mode="after")
    def _check_details(self) -> PracticeRecordDetails:
        check_practice_details(self.model_dump())
        return self


class PracticeRecordView(PracticeRecordDetails):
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
        return cls.model_validate(record.to_dict())


class PracticeRecordList(BaseDTO):
    items: tuple[PracticeRecordView, ...]
    # Ids of the records deleted here, so take recovery offers no take whose record is gone.
    deleted_ids: tuple[str, ...]


class PracticeRecordCreate(PracticeRecordDetails):
    """A practice-session summary submitted from the Practice surface.

    The server stamps the timestamp; the client supplies the small summary it
    computed from the live session.
    """

    # The all-or-nothing part of _check_target_band, in the JSON schema so the
    # browser's generated validator enforces it. JSON Schema cannot compare two
    # fields, so target_high > target_low is checked only by the validator.
    model_config = ConfigDict(
        json_schema_extra={
            **_DETAILS_SCHEMA,
            "anyOf": [
                {
                    "properties": {field: {"type": "number"} for field in _TARGET_BAND_FIELDS},
                    "required": list(_TARGET_BAND_FIELDS),
                },
                {"properties": {field: {"type": "null"} for field in _TARGET_BAND_FIELDS}},
            ],
        }
    )

    duration_seconds: float = Field(ge=0)
    # None when the take was practiced with no pitch band targeted (a
    # tracking-only profile has nothing to score against; a fabricated 0%
    # would read as a terrible take on Home). Present on every banded take.
    percent_in_target: float | None = Field(default=None, ge=0, le=100)
    # The take's id from Start, so a retried Save (e.g. the POST response was
    # lost to a network blip) is idempotent: the store returns the stored row
    # when the id already exists instead of writing a duplicate.
    record_id: RecordId
    # Free-form display label; intentionally not validated against the exercise
    # library — a stale/unknown label is harmless metadata, never an index key.
    exercise: str | None = None
    exercise_id: str | None = Field(default=None, max_length=64)
    exercise_adherence: float | None = Field(default=None, ge=0, le=100)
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
