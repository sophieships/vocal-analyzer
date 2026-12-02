"""The interpretation of a take, frozen when capture starts."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import MISSING, asdict, dataclass, fields, is_dataclass
from datetime import datetime
from types import UnionType
from typing import (
    Annotated,
    Any,
    ClassVar,
    Literal,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from annotated_types import Ge, Gt, Le, MaxLen, MinLen
from pydantic import StringConstraints

from vocal_analyzer.exercises.models import ErrorUnit
from vocal_analyzer.exercises.targets import PitchAnchorSource

FeedbackMode = Literal["guide", "glance", "blind"]

# RFC 3339 date-time with a mandatory offset; ``datetime.fromisoformat`` alone also
# accepts a space separator, the basic format and a bare hour offset.
STARTED_AT_PATTERN = (
    r"^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T"
    r"([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]+)?"
    r"(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])$"
)
StartedAt = Annotated[str, StringConstraints(pattern=STARTED_AT_PATTERN)]
# The canonical lowercase UUID a take gets at Start.
UUID_PATTERN = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# A stored practice record id: a UUID, or the 12 hex characters the installed app
# made for a create without an id before every create carried one.
StoredRecordId = Annotated[str, StringConstraints(pattern=f"^({UUID_PATTERN}|[0-9a-f]{{12}})$")]
SegmentId = Annotated[str, MinLen(1), MaxLen(32)]
NonEmpty = Annotated[str, MinLen(1)]
# Sixteen hex characters: goal_fingerprint and definition_digest.
Fingerprint = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
PositiveHz = Annotated[float, Gt(0)]


def _validate(value: Any, annotation: Any, path: str) -> None:
    origin, args = get_origin(annotation), get_args(annotation)
    if origin in (UnionType, Union):
        if value is None and type(None) in args:
            return
        _validate(value, next(arg for arg in args if arg is not type(None)), path)
    elif origin is Literal:
        if value not in args or type(value) is not type(args[0]):
            raise ValueError(f"{path} must be one of {args}")
    elif origin is tuple:
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{path} must be an array")
        for item in value:
            _validate(item, args[0], path)
    elif is_dataclass(annotation):
        if not isinstance(value, Mapping):
            raise ValueError(f"{path} must be an object")
        members = {field.name: field for field in fields(annotation)}
        if set(value) - members.keys():
            raise ValueError(f"{path} has unknown fields: {sorted(set(value) - members.keys())}")
        hints = get_type_hints(annotation, include_extras=True)
        for name, field in members.items():
            if name in value:
                _validate(value[name], hints[name], f"{path}.{name}")
            elif field.default is MISSING:
                raise ValueError(f"{path}.{name} is required")
    elif origin is Annotated:
        inner, *constraints = args
        _validate(value, inner, path)
        for constraint in constraints:
            _constrain(value, constraint, path)
    elif annotation is float:
        try:
            finite = type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError(f"{path} must be a finite number")
    elif type(value) is not annotation:
        raise ValueError(f"{path} must be {annotation.__name__}")


def _constrain(value: Any, constraint: object, path: str) -> None:
    unit = "characters" if isinstance(value, str) else "items"
    if isinstance(constraint, MinLen) and len(value) < constraint.min_length:
        raise ValueError(f"{path} must have at least {constraint.min_length} {unit}")
    if isinstance(constraint, MaxLen) and len(value) > constraint.max_length:
        raise ValueError(f"{path} must have at most {constraint.max_length} {unit}")
    if isinstance(constraint, Ge) and value < constraint.ge:
        raise ValueError(f"{path} must be at least {constraint.ge}")
    if isinstance(constraint, Gt) and value <= constraint.gt:
        raise ValueError(f"{path} must be greater than {constraint.gt}")
    if isinstance(constraint, Le) and value > constraint.le:
        raise ValueError(f"{path} must be at most {constraint.le}")
    if (
        isinstance(constraint, StringConstraints)
        and constraint.pattern is not None
        and re.fullmatch(constraint.pattern, value) is None
    ):
        raise ValueError(f"{path} must match {constraint.pattern}")


class _ContextFields:
    __pydantic_config__: ClassVar[dict[str, Any]] = {"extra": "forbid", "allow_inf_nan": False}


@dataclass(frozen=True)
class TakeExercise(_ContextFields):
    id: NonEmpty
    schema_version: NonEmpty
    definition_digest: Fingerprint


@dataclass(frozen=True)
class TakeScoreMethod(_ContextFields):
    score_version: NonEmpty
    error_unit: ErrorUnit
    tolerance: Annotated[float, Gt(0)]
    tolerance_unit: ErrorUnit
    contour_version: NonEmpty
    separation_policy: Literal["scored", "unscored-narrow-span", "band-only"] | None


@dataclass(frozen=True)
class TakeTarget(_ContextFields):
    anchor_hz: PositiveHz | None
    anchor_source: PitchAnchorSource | None
    anchor_source_record_id: StoredRecordId | None
    goal_fingerprint: Fingerprint | None
    goal_low_hz: PositiveHz | None
    goal_high_hz: PositiveHz | None
    goal_direction: Literal["up", "down", "center"] | None


@dataclass(frozen=True)
class TakeSupplied(_ContextFields):
    sequence_id: NonEmpty | None
    start_segment_id: SegmentId | None
    text_ids: tuple[SegmentId, ...] | None
    chain_vowel: Annotated[str, MinLen(1), MaxLen(16)] | None
    chain_index: Annotated[int, Ge(1)] | None
    chain_step: Annotated[int, Ge(1), Le(5)] | None
    passage_id: (
        Annotated[str, StringConstraints(pattern=r"^(standard-passage|custom-[0-9a-f]{16})$")]
        | None
    ) = None


@dataclass(frozen=True)
class FeedbackInterval(_ContextFields):
    sequence_id: NonEmpty
    segment_id: SegmentId
    start_s: Annotated[float, Ge(0)]
    end_s: Annotated[float, Ge(0)] | None
    mode: FeedbackMode


@dataclass(frozen=True)
class TakeFeedback(_ContextFields):
    saved_mode: FeedbackMode
    intervals: tuple[FeedbackInterval, ...]
    excluded_frames: Annotated[int, Ge(0)]


@dataclass(frozen=True)
class TakeContext(_ContextFields):
    record_id: StoredRecordId
    started_at: StartedAt
    exercise: TakeExercise | None
    score_method: TakeScoreMethod | None
    target: TakeTarget
    supplied: TakeSupplied
    feedback: TakeFeedback
    sequence_outcome: Literal["complete", "incomplete"] | None = None
    snapshot_source_record_id: StoredRecordId | None = None
    assessment_id: StoredRecordId | None = None
    context_version: Literal["take-context-v1"] = "take-context-v1"

    def __post_init__(self) -> None:
        self.validate_dict(asdict(self))

    @classmethod
    def validate_dict(cls, data: Mapping[str, Any]) -> None:
        _validate(data, cls, "context")
        try:
            started = datetime.fromisoformat(data["started_at"])
        except ValueError as exc:
            raise ValueError("started_at must be ISO 8601 with an offset") from exc
        if started.utcoffset() is None:
            raise ValueError("started_at must be ISO 8601 with an offset")
        for index, interval in enumerate(data["feedback"]["intervals"]):
            if interval["end_s"] is not None and interval["end_s"] < interval["start_s"]:
                raise ValueError(
                    f"context.feedback.intervals[{index}].end_s must not precede start_s"
                )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TakeContext:
        cls.validate_dict(data)
        feedback = data["feedback"]
        supplied = data["supplied"]
        return cls(
            **{
                **data,
                "exercise": None if data["exercise"] is None else TakeExercise(**data["exercise"]),
                "score_method": (
                    None
                    if data["score_method"] is None
                    else TakeScoreMethod(**data["score_method"])
                ),
                "target": TakeTarget(**data["target"]),
                "supplied": TakeSupplied(
                    **{
                        **supplied,
                        "text_ids": (
                            None if supplied["text_ids"] is None else tuple(supplied["text_ids"])
                        ),
                    }
                ),
                "feedback": TakeFeedback(
                    **{
                        **feedback,
                        "intervals": tuple(
                            FeedbackInterval(**row) for row in feedback["intervals"]
                        ),
                    }
                ),
            }
        )
