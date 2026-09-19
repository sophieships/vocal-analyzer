"""Typed contracts for guided realtime voice exercises."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Any, Final, Literal, TypeAlias

EXERCISE_SCHEMA_VERSION: Final[str] = "exercise-definition-v1"
EXERCISE_SCORE_SCHEMA_VERSION: Final[str] = "exercise-score-v2"
EXERCISE_SUMMARY_SCHEMA_VERSION: Final[str] = "exercise-summary-v1"

ExerciseKind: TypeAlias = Literal[
    "constant_pitch",
    "pitch_glide",
    "pitch_stair",
    "chant",
    "intonation",
    "resonance_target",
    "sovte_warmup",
    "phrase_read",
    "carryover_prompt",
]
ExerciseMetric: TypeAlias = Literal["pitch_hz", "formant_dispersion_hz"]
# Where an exercise sits in a guided session ladder (warmup → drill → phrase →
# carryover). Display/sequencing metadata only — it never changes how a frame is
# scored (that is `metric` + `tolerance`), so it stays additive to the score path.
StageKind: TypeAlias = Literal["warmup", "drill", "phrase", "carryover"]
ExerciseReasonCode: TypeAlias = Literal[
    "target_met",
    "below_target",
    "above_target",
    "unvoiced",
    "missing_metric",
    "live_preview",
    "pitch_ambiguous",
    "experimental_resonance",
    "uncalibrated_estimator",
]

VALID_EXERCISE_KINDS: Final[tuple[ExerciseKind, ...]] = (
    "constant_pitch",
    "pitch_glide",
    "pitch_stair",
    "chant",
    "intonation",
    "resonance_target",
    "sovte_warmup",
    "phrase_read",
    "carryover_prompt",
)
VALID_EXERCISE_METRICS: Final[tuple[ExerciseMetric, ...]] = (
    "pitch_hz",
    "formant_dispersion_hz",
)
VALID_STAGE_KINDS: Final[tuple[StageKind, ...]] = (
    "warmup",
    "drill",
    "phrase",
    "carryover",
)
VALID_EXERCISE_REASONS: Final[tuple[ExerciseReasonCode, ...]] = (
    "target_met",
    "below_target",
    "above_target",
    "unvoiced",
    "missing_metric",
    "live_preview",
    "pitch_ambiguous",
    "experimental_resonance",
    "uncalibrated_estimator",
)


def _finite(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    numeric = float(value)
    if not isfinite(numeric):
        raise ValueError(f"{name} must be finite")
    return numeric


def _positive(name: str, value: object) -> float:
    numeric = _finite(name, value)
    if numeric <= 0:
        raise ValueError(f"{name} must be positive")
    return numeric


def _non_negative(name: str, value: object) -> float:
    numeric = _finite(name, value)
    if numeric < 0:
        raise ValueError(f"{name} must be non-negative")
    return numeric


def _probability(name: str, value: object) -> float:
    numeric = _finite(name, value)
    if not 0.0 <= numeric <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1")
    return numeric


def _string(data: Mapping[str, Any], key: str) -> str:
    value = data[key]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _boolean(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def _integer(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    return value


def _reason_tuple(values: Sequence[str]) -> tuple[ExerciseReasonCode, ...]:
    reasons: list[ExerciseReasonCode] = []
    for value in values:
        if value not in VALID_EXERCISE_REASONS:
            raise ValueError("unsupported exercise reason code")
        reasons.append(value)
    return tuple(reasons)


@dataclass(frozen=True)
class ExerciseTargetPoint:
    """One timestamped target point in an exercise contour."""

    time_s: float
    value: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "time_s", _non_negative("time_s", self.time_s))
        object.__setattr__(self, "value", _positive("value", self.value))

    def to_dict(self) -> dict[str, float]:
        return {"time_s": self.time_s, "value": self.value}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExerciseTargetPoint:
        return cls(time_s=_finite("time_s", data["time_s"]), value=_finite("value", data["value"]))


@dataclass(frozen=True)
class ExerciseDefinition:
    """A schema-versioned realtime exercise ready for scoring."""

    id: str
    title: str
    kind: ExerciseKind
    metric: ExerciseMetric
    duration_s: float
    tolerance: float
    targets: tuple[ExerciseTargetPoint, ...]
    summary: str = ""
    # External-focus coaching copy ("bright, like calling across a room") shown
    # under the gauges. Additive and optional — an empty cue renders nothing.
    cue: str = ""
    # Ladder position (warmup/drill/phrase/carryover). Defaults to ``drill`` so
    # every pre-existing exercise stays a drill without a call-site change.
    stage_kind: StageKind = "drill"
    scoring_enabled: bool = True
    schema_version: str = EXERCISE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != EXERCISE_SCHEMA_VERSION:
            raise ValueError(f"schema_version must be {EXERCISE_SCHEMA_VERSION!r}")
        _boolean("scoring_enabled", self.scoring_enabled)
        if not self.id:
            raise ValueError("id must be non-empty")
        if not self.title:
            raise ValueError("title must be non-empty")
        if self.kind not in VALID_EXERCISE_KINDS:
            raise ValueError("unsupported exercise kind")
        if self.metric not in VALID_EXERCISE_METRICS:
            raise ValueError("unsupported exercise metric")
        if self.stage_kind not in VALID_STAGE_KINDS:
            raise ValueError("unsupported exercise stage kind")
        object.__setattr__(self, "duration_s", _positive("duration_s", self.duration_s))
        object.__setattr__(self, "tolerance", _positive("tolerance", self.tolerance))
        if not self.targets:
            raise ValueError("targets must not be empty")
        targets = tuple(sorted(self.targets, key=lambda point: point.time_s))
        if targets[0].time_s != 0.0:
            raise ValueError("first target must start at 0.0s")
        if targets[-1].time_s > self.duration_s:
            raise ValueError("target times must not exceed duration_s")
        object.__setattr__(self, "targets", targets)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "title": self.title,
            "kind": self.kind,
            "metric": self.metric,
            "duration_s": self.duration_s,
            "tolerance": self.tolerance,
            "targets": [target.to_dict() for target in self.targets],
            "summary": self.summary,
            "cue": self.cue,
            "stage_kind": self.stage_kind,
            "scoring_enabled": self.scoring_enabled,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExerciseDefinition:
        raw_targets = data.get("targets")
        if not isinstance(raw_targets, list):
            raise ValueError("targets must be an array")
        return cls(
            schema_version=_string(data, "schema_version"),
            id=_string(data, "id"),
            title=_string(data, "title"),
            kind=_string(data, "kind"),  # type: ignore[arg-type]
            metric=_string(data, "metric"),  # type: ignore[arg-type]
            duration_s=_finite("duration_s", data["duration_s"]),
            tolerance=_finite("tolerance", data["tolerance"]),
            targets=tuple(ExerciseTargetPoint.from_dict(row) for row in raw_targets),
            scoring_enabled=_boolean("scoring_enabled", data.get("scoring_enabled", True)),
            summary=str(data.get("summary", "")),
            cue=str(data.get("cue", "")),
            # Legacy payloads (pre-ladder) carry no stage_kind — default to drill.
            stage_kind=str(data.get("stage_kind", "drill")),  # type: ignore[arg-type]
        )


@dataclass(frozen=True)
class ExerciseFrameScore:
    """Per-packet exercise target adherence."""

    exercise_id: str
    timestamp_s: float
    metric: ExerciseMetric
    target_value: float
    observed_value: float | None
    error: float | None
    within_target: bool
    score: float
    reasons: tuple[ExerciseReasonCode, ...]
    schema_version: str = EXERCISE_SCORE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != EXERCISE_SCORE_SCHEMA_VERSION:
            raise ValueError(f"schema_version must be {EXERCISE_SCORE_SCHEMA_VERSION!r}")
        if not self.exercise_id:
            raise ValueError("exercise_id must be non-empty")
        if self.metric not in VALID_EXERCISE_METRICS:
            raise ValueError("unsupported exercise metric")
        object.__setattr__(self, "timestamp_s", _non_negative("timestamp_s", self.timestamp_s))
        object.__setattr__(self, "target_value", _positive("target_value", self.target_value))
        if self.observed_value is not None:
            object.__setattr__(
                self,
                "observed_value",
                _positive("observed_value", self.observed_value),
            )
        if self.error is not None:
            object.__setattr__(self, "error", _finite("error", self.error))
        object.__setattr__(self, "within_target", _boolean("within_target", self.within_target))
        object.__setattr__(self, "score", _probability("score", self.score))
        object.__setattr__(self, "reasons", _reason_tuple(self.reasons))

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "exercise_id": self.exercise_id,
            "timestamp_s": self.timestamp_s,
            "metric": self.metric,
            "target_value": self.target_value,
            "observed_value": self.observed_value,
            "error": self.error,
            "within_target": self.within_target,
            "score": self.score,
            "reasons": list(self.reasons),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExerciseFrameScore:
        raw_reasons = data.get("reasons")
        if not isinstance(raw_reasons, list):
            raise ValueError("reasons must be an array")
        return cls(
            schema_version=_string(data, "schema_version"),
            exercise_id=_string(data, "exercise_id"),
            timestamp_s=_finite("timestamp_s", data["timestamp_s"]),
            metric=_string(data, "metric"),  # type: ignore[arg-type]
            target_value=_finite("target_value", data["target_value"]),
            observed_value=(
                _finite("observed_value", data["observed_value"])
                if data.get("observed_value") is not None
                else None
            ),
            error=(_finite("error", data["error"]) if data.get("error") is not None else None),
            within_target=_boolean("within_target", data["within_target"]),
            score=_finite("score", data["score"]),
            reasons=_reason_tuple(tuple(str(reason) for reason in raw_reasons)),
        )


@dataclass(frozen=True)
class ExerciseSessionSummary:
    """Aggregate adherence for a realtime exercise session."""

    exercise_id: str
    frame_count: int
    scored_frame_count: int
    adherence: float
    mean_abs_error: float | None
    schema_version: str = EXERCISE_SUMMARY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != EXERCISE_SUMMARY_SCHEMA_VERSION:
            raise ValueError(f"schema_version must be {EXERCISE_SUMMARY_SCHEMA_VERSION!r}")
        if not self.exercise_id:
            raise ValueError("exercise_id must be non-empty")
        object.__setattr__(self, "frame_count", _integer("frame_count", self.frame_count))
        object.__setattr__(
            self,
            "scored_frame_count",
            _integer("scored_frame_count", self.scored_frame_count),
        )
        if self.frame_count < 0 or self.scored_frame_count < 0:
            raise ValueError("frame counts must be non-negative")
        if self.scored_frame_count > self.frame_count:
            raise ValueError("scored_frame_count must not exceed frame_count")
        object.__setattr__(self, "adherence", _probability("adherence", self.adherence))
        if self.mean_abs_error is not None:
            object.__setattr__(
                self,
                "mean_abs_error",
                _non_negative("mean_abs_error", self.mean_abs_error),
            )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "exercise_id": self.exercise_id,
            "frame_count": self.frame_count,
            "scored_frame_count": self.scored_frame_count,
            "adherence": self.adherence,
            "mean_abs_error": self.mean_abs_error,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExerciseSessionSummary:
        return cls(
            schema_version=_string(data, "schema_version"),
            exercise_id=_string(data, "exercise_id"),
            frame_count=_integer("frame_count", data["frame_count"]),
            scored_frame_count=_integer("scored_frame_count", data["scored_frame_count"]),
            adherence=_finite("adherence", data["adherence"]),
            mean_abs_error=(
                _finite("mean_abs_error", data["mean_abs_error"])
                if data.get("mean_abs_error") is not None
                else None
            ),
        )
