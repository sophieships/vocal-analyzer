"""Typed contracts for guided realtime voice exercises."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, TypeAlias

from vocal_analyzer.exercises.parsing import (
    array,
    boolean,
    finite,
    integer,
    mapping,
    non_negative,
    positive,
    probability,
    string,
)
from vocal_analyzer.exercises.segments import SegmentSequence
from vocal_analyzer.exercises.targets import PitchAnchorSource

EXERCISE_SCHEMA_VERSION: Final[str] = "exercise-definition-v2"
EXERCISE_SCORE_SCHEMA_VERSION: Final[str] = "exercise-score-v3"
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
        object.__setattr__(self, "time_s", non_negative("time_s", self.time_s))
        object.__setattr__(self, "value", positive("value", self.value))

    def to_dict(self) -> dict[str, float]:
        return {"time_s": self.time_s, "value": self.value}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, field: str = "targets") -> ExerciseTargetPoint:
        mapping(data, cls, field)
        return cls(
            time_s=finite(f"{field}.time_s", data.get("time_s")),
            value=finite(f"{field}.value", data.get("value")),
        )


ErrorUnit: TypeAlias = Literal["cents", "hz"]
# F20: whether a moving pitch contour separates its targets enough to score.
SeparationPolicy: TypeAlias = Literal["scored", "unscored-narrow-span", "band-only"]
UNSCORED_REASONS: Final[dict[str, str]] = {
    "unscored-narrow-span": "steps too close to score",
    "band-only": "scored on the target band",
}
MOVING_PITCH_KINDS: Final[tuple[ExerciseKind, ...]] = ("pitch_stair", "pitch_glide", "intonation")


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
    guardrail: Literal["pitch_band"] | None = None
    tolerance_unit: ErrorUnit = "hz"
    sequences: tuple[SegmentSequence, ...] = ()
    syllable_points: tuple[ExerciseTargetPoint, ...] = ()
    schema_version: Literal["exercise-definition-v2"] = "exercise-definition-v2"

    def __post_init__(self) -> None:
        if self.schema_version != EXERCISE_SCHEMA_VERSION:
            raise ValueError(f"schema_version must be {EXERCISE_SCHEMA_VERSION!r}")
        boolean("scoring_enabled", self.scoring_enabled)
        if self.guardrail is not None and (
            self.guardrail != "pitch_band"
            or self.metric != "formant_dispersion_hz"
            or self.scoring_enabled
        ):
            raise ValueError("a pitch guardrail requires an unscored resonance cue")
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
        object.__setattr__(self, "duration_s", positive("duration_s", self.duration_s))
        object.__setattr__(self, "tolerance", positive("tolerance", self.tolerance))
        # An unscored exercise may prescribe no value; a scored one needs a target to score against.
        if not self.targets and self.scoring_enabled:
            raise ValueError("a scored exercise needs targets")
        targets = tuple(sorted(self.targets, key=lambda point: point.time_s))
        if targets and targets[0].time_s != 0.0:
            raise ValueError("first target must start at 0.0s")
        if targets and targets[-1].time_s > self.duration_s:
            raise ValueError("target times must not exceed duration_s")
        object.__setattr__(self, "targets", targets)
        if self.tolerance_unit not in ("cents", "hz"):
            raise ValueError("unsupported tolerance_unit")
        object.__setattr__(self, "sequences", tuple(self.sequences))
        object.__setattr__(self, "syllable_points", tuple(self.syllable_points))
        ids = [sequence.id for sequence in self.sequences]
        if len(set(ids)) != len(ids):
            raise ValueError("sequences must have unique ids")
        if any(point.time_s > self.duration_s for point in self.syllable_points):
            raise ValueError("syllable_points times must not exceed duration_s")
        members = Counter(s.group for s in self.sequences if s.group is not None)
        for sequence in self.sequences:
            supplied = sequence.supplied_group
            if supplied is not None and members[supplied] <= (sequence.group == supplied):
                raise ValueError("supplied_group must name another sequence's group")
            for segment in sequence.segments:
                if segment.advance == "steady" and not self.scoring_enabled:
                    raise ValueError("steady advance requires a scored target")
                if segment.syllables and len(segment.syllables) != len(self.syllable_points):
                    raise ValueError("syllables require one syllable per syllable_points entry")

    @property
    def separation_policy(self) -> SeparationPolicy | None:
        """Leave a moving pitch contour unscored when one constant pitch fits every target.

        The windows around the lowest and highest targets overlap when
        max - tol <= min + tol in Hz, or max * 2^(-tol/1200) <= min * 2^(tol/1200)
        in cents; then a flat voice would score as a perfect contour. Phrase is
        always "band-only": its take is scored on the band, never on the contour.
        """
        if self.kind == "phrase_read":
            return "band-only"
        if self.kind not in MOVING_PITCH_KINDS or not self.targets:
            return None
        low = min(point.value for point in self.targets)
        high = max(point.value for point in self.targets)
        if self.tolerance_unit == "cents":
            top, bottom = high * 2 ** (-self.tolerance / 1200), low * 2 ** (self.tolerance / 1200)
        else:
            top, bottom = high - self.tolerance, low + self.tolerance
        return "unscored-narrow-span" if top <= bottom else "scored"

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
            "guardrail": self.guardrail,
            "stage_kind": self.stage_kind,
            "scoring_enabled": self.scoring_enabled,
            "tolerance_unit": self.tolerance_unit,
            "sequences": [sequence.to_dict() for sequence in self.sequences],
            "syllable_points": [point.to_dict() for point in self.syllable_points],
            "separation_policy": self.separation_policy,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExerciseDefinition:
        raw_targets = data.get("targets")
        if not isinstance(raw_targets, list):
            raise ValueError("targets must be an array")
        return cls(
            schema_version=string(data, "schema_version"),  # type: ignore[arg-type]
            id=string(data, "id"),
            title=string(data, "title"),
            kind=string(data, "kind"),  # type: ignore[arg-type]
            metric=string(data, "metric"),  # type: ignore[arg-type]
            duration_s=finite("duration_s", data.get("duration_s")),
            tolerance=finite("tolerance", data.get("tolerance")),
            targets=tuple(ExerciseTargetPoint.from_dict(row) for row in raw_targets),
            tolerance_unit=data.get("tolerance_unit", "hz"),
            sequences=tuple(
                SegmentSequence.from_dict(row, path=f"sequences[{index}]")
                for index, row in enumerate(array(data, "sequences"))
            ),
            syllable_points=tuple(
                ExerciseTargetPoint.from_dict(row, field="syllable_points")
                for row in array(data, "syllable_points")
            ),
            scoring_enabled=boolean("scoring_enabled", data.get("scoring_enabled", True)),
            guardrail=data.get("guardrail"),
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
    target_value: float | None
    observed_value: float | None
    error: float | None
    within_target: bool
    score: float
    reasons: tuple[ExerciseReasonCode, ...]
    error_unit: ErrorUnit = "hz"
    reason: str | None = None
    schema_version: str = EXERCISE_SCORE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != EXERCISE_SCORE_SCHEMA_VERSION:
            raise ValueError(f"schema_version must be {EXERCISE_SCORE_SCHEMA_VERSION!r}")
        if not self.exercise_id:
            raise ValueError("exercise_id must be non-empty")
        if self.reason is not None and not isinstance(self.reason, str):
            raise ValueError("reason must be a string or null")
        if self.metric not in VALID_EXERCISE_METRICS:
            raise ValueError("unsupported exercise metric")
        object.__setattr__(self, "timestamp_s", non_negative("timestamp_s", self.timestamp_s))
        if self.target_value is not None:
            object.__setattr__(self, "target_value", positive("target_value", self.target_value))
        if self.observed_value is not None:
            object.__setattr__(
                self,
                "observed_value",
                positive("observed_value", self.observed_value),
            )
        if self.error is not None:
            object.__setattr__(self, "error", finite("error", self.error))
        object.__setattr__(self, "within_target", boolean("within_target", self.within_target))
        if self.error_unit not in ("cents", "hz"):
            raise ValueError("unsupported error_unit")
        object.__setattr__(self, "score", probability("score", self.score))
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
            "error_unit": self.error_unit,
            "reason": self.reason,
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
            schema_version=string(data, "schema_version"),
            exercise_id=string(data, "exercise_id"),
            timestamp_s=finite("timestamp_s", data["timestamp_s"]),
            metric=string(data, "metric"),  # type: ignore[arg-type]
            target_value=(
                finite("target_value", data["target_value"])
                if data["target_value"] is not None
                else None
            ),
            observed_value=(
                finite("observed_value", data["observed_value"])
                if data.get("observed_value") is not None
                else None
            ),
            error_unit=data.get("error_unit", "hz"),
            reason=data.get("reason"),
            error=(finite("error", data["error"]) if data.get("error") is not None else None),
            within_target=boolean("within_target", data["within_target"]),
            score=finite("score", data["score"]),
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
    reason: str | None = None
    pitch_anchor_source: PitchAnchorSource | None = None
    schema_version: str = EXERCISE_SUMMARY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != EXERCISE_SUMMARY_SCHEMA_VERSION:
            raise ValueError(f"schema_version must be {EXERCISE_SUMMARY_SCHEMA_VERSION!r}")
        if not self.exercise_id:
            raise ValueError("exercise_id must be non-empty")
        if self.pitch_anchor_source not in (None, "default", "history", "saved", "assessment"):
            raise ValueError("unsupported pitch_anchor_source")
        if self.reason is not None and not isinstance(self.reason, str):
            raise ValueError("reason must be a string or null")
        object.__setattr__(self, "frame_count", integer("frame_count", self.frame_count))
        object.__setattr__(
            self,
            "scored_frame_count",
            integer("scored_frame_count", self.scored_frame_count),
        )
        if self.frame_count < 0 or self.scored_frame_count < 0:
            raise ValueError("frame counts must be non-negative")
        if self.scored_frame_count > self.frame_count:
            raise ValueError("scored_frame_count must not exceed frame_count")
        object.__setattr__(self, "adherence", probability("adherence", self.adherence))
        if self.mean_abs_error is not None:
            object.__setattr__(
                self,
                "mean_abs_error",
                non_negative("mean_abs_error", self.mean_abs_error),
            )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "exercise_id": self.exercise_id,
            "frame_count": self.frame_count,
            "scored_frame_count": self.scored_frame_count,
            "adherence": self.adherence,
            "mean_abs_error": self.mean_abs_error,
            "pitch_anchor_source": self.pitch_anchor_source,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExerciseSessionSummary:
        return cls(
            schema_version=string(data, "schema_version"),
            exercise_id=string(data, "exercise_id"),
            reason=data.get("reason"),
            pitch_anchor_source=data.get("pitch_anchor_source"),
            frame_count=integer("frame_count", data["frame_count"]),
            scored_frame_count=integer("scored_frame_count", data["scored_frame_count"]),
            adherence=finite("adherence", data["adherence"]),
            mean_abs_error=(
                finite("mean_abs_error", data["mean_abs_error"])
                if data.get("mean_abs_error") is not None
                else None
            ),
        )
