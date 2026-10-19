"""The interpretation of a take, frozen when capture starts."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import MISSING, asdict, dataclass, fields, is_dataclass
from datetime import datetime
from types import UnionType
from typing import Any, ClassVar, Literal, Union, get_args, get_origin, get_type_hints

from vocal_analyzer.exercises.models import ErrorUnit
from vocal_analyzer.exercises.targets import PitchAnchorSource

FeedbackMode = Literal["guide", "glance", "blind"]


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
        hints = get_type_hints(annotation)
        for name, field in members.items():
            if name in value:
                _validate(value[name], hints[name], f"{path}.{name}")
            elif field.default is MISSING:
                raise ValueError(f"{path}.{name} is required")
    elif annotation is float:
        try:
            finite = type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError(f"{path} must be a finite number")
    elif type(value) is not annotation:
        raise ValueError(f"{path} must be {annotation.__name__}")


class _ContextFields:
    __pydantic_config__: ClassVar[dict[str, Any]] = {"extra": "forbid", "allow_inf_nan": False}


@dataclass(frozen=True)
class TakeExercise(_ContextFields):
    id: str
    schema_version: str
    definition_digest: str


@dataclass(frozen=True)
class TakeScoreMethod(_ContextFields):
    score_version: str
    error_unit: ErrorUnit
    tolerance: float
    tolerance_unit: ErrorUnit
    contour_version: str
    separation_policy: Literal["scored", "unscored-narrow-span"] | None


@dataclass(frozen=True)
class TakeTarget(_ContextFields):
    anchor_hz: float | None
    anchor_source: PitchAnchorSource | None
    anchor_source_record_id: str | None
    goal_fingerprint: str | None
    goal_low_hz: float | None
    goal_high_hz: float | None
    goal_direction: Literal["up", "down", "center"] | None


@dataclass(frozen=True)
class TakeSupplied(_ContextFields):
    sequence_id: str | None
    start_segment_id: str | None
    text_ids: tuple[str, ...] | None
    chain_vowel: str | None
    chain_index: int | None
    chain_step: int | None


@dataclass(frozen=True)
class FeedbackInterval(_ContextFields):
    sequence_id: str
    segment_id: str
    start_s: float
    end_s: float | None
    mode: FeedbackMode


@dataclass(frozen=True)
class TakeFeedback(_ContextFields):
    saved_mode: FeedbackMode
    intervals: tuple[FeedbackInterval, ...]
    excluded_frames: int


@dataclass(frozen=True)
class TakeContext(_ContextFields):
    record_id: str
    started_at: str
    exercise: TakeExercise | None
    score_method: TakeScoreMethod | None
    target: TakeTarget
    supplied: TakeSupplied
    feedback: TakeFeedback
    sequence_outcome: Literal["complete", "incomplete"] | None = None
    snapshot_source_record_id: str | None = None
    assessment_id: str | None = None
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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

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
