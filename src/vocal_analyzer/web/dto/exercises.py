"""DTOs for realtime exercise library endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from vocal_analyzer.exercises.library import (
    EXERCISE_LIBRARY_SCHEMA_VERSION,
    SessionPlan,
    SessionStage,
)
from vocal_analyzer.exercises.models import (
    ErrorUnit,
    ExerciseDefinition,
    ExerciseKind,
    ExerciseMetric,
    ExerciseTargetPoint,
    SeparationPolicy,
    StageKind,
)
from vocal_analyzer.exercises.segments import (
    FeedbackVisibility,
    Segment,
    SegmentAdvance,
    SegmentSequence,
    SequenceEnd,
    SequenceStart,
)
from vocal_analyzer.exercises.targets import ExerciseTargetProfile, PitchAnchorSource
from vocal_analyzer.web.dto._base import BaseDTO


class ExerciseTargetProfileView(BaseDTO):
    pitch_anchor_hz: float
    pitch_low_hz: float
    pitch_high_hz: float
    resonance_anchor_hz: float
    history_count: int
    pitch_anchor_source: PitchAnchorSource = "default"

    @classmethod
    def from_domain(cls, profile: ExerciseTargetProfile) -> ExerciseTargetProfileView:
        return cls(
            pitch_anchor_hz=profile.pitch_anchor_hz,
            pitch_low_hz=profile.pitch_low_hz,
            pitch_high_hz=profile.pitch_high_hz,
            resonance_anchor_hz=profile.resonance_anchor_hz,
            history_count=profile.history_count,
            pitch_anchor_source=profile.pitch_anchor_source,
        )


class ExerciseTargetPointView(BaseDTO):
    time_s: float
    value: float

    @classmethod
    def from_domain(cls, point: ExerciseTargetPoint) -> ExerciseTargetPointView:
        return cls(**point.to_dict())


class SegmentView(BaseDTO):
    id: str = Field(min_length=1, max_length=32)
    text: str | None = None
    title: str | None = None
    instruction: str | None = None
    syllables: tuple[str, ...] = ()
    feedback: FeedbackVisibility = "default"
    shows_supplied_text: bool = False
    advance: SegmentAdvance = "manual"

    @classmethod
    def from_domain(cls, segment: Segment) -> SegmentView:
        return cls.model_validate(segment.to_dict())


class SegmentSequenceView(BaseDTO):
    id: str
    title: str
    segments: tuple[SegmentView, ...] = Field(min_length=1)
    end: SequenceEnd
    start: SequenceStart
    description: str = ""
    group: str | None = None
    supplied_group: str | None = None

    @classmethod
    def from_domain(cls, sequence: SegmentSequence) -> SegmentSequenceView:
        return cls.model_validate(sequence.to_dict())


class ExerciseDefinitionView(BaseDTO):
    model_config = ConfigDict(allow_inf_nan=False)
    schema_version: Literal["exercise-definition-v2"]
    id: str
    title: str
    scoring_enabled: bool = True
    kind: ExerciseKind
    metric: ExerciseMetric
    duration_s: float
    tolerance: float
    tolerance_unit: ErrorUnit = "hz"
    sequences: tuple[SegmentSequenceView, ...] = ()
    syllable_points: tuple[ExerciseTargetPointView, ...] = ()
    targets: tuple[ExerciseTargetPointView, ...]
    summary: str
    cue: str
    stage_kind: StageKind
    separation_policy: SeparationPolicy | None = None

    @model_validator(mode="after")
    def _check_definition(self) -> ExerciseDefinitionView:
        ExerciseDefinition.from_dict(self.model_dump(mode="json"))
        return self

    @classmethod
    def from_domain(cls, exercise: ExerciseDefinition) -> ExerciseDefinitionView:
        return cls.model_validate(exercise.to_dict())


class SessionStageView(BaseDTO):
    exercise_id: str
    stage_kind: StageKind
    title: str
    duration_s: float

    @classmethod
    def from_domain(cls, stage: SessionStage) -> SessionStageView:
        return cls(
            exercise_id=stage.exercise_id,
            stage_kind=stage.stage_kind,
            title=stage.title,
            duration_s=stage.duration_s,
        )


class SessionPlanView(BaseDTO):
    schema_version: str
    plan_id: str
    title: str
    rationale: str
    stages: tuple[SessionStageView, ...]

    @classmethod
    def from_domain(cls, plan: SessionPlan) -> SessionPlanView:
        return cls(
            schema_version=plan.schema_version,
            plan_id=plan.plan_id,
            title=plan.title,
            rationale=plan.rationale,
            stages=tuple(SessionStageView.from_domain(stage) for stage in plan.stages),
        )


class ExerciseLibraryView(BaseDTO):
    schema_version: str = EXERCISE_LIBRARY_SCHEMA_VERSION
    profile: ExerciseTargetProfileView
    items: tuple[ExerciseDefinitionView, ...]
    session_plan: SessionPlanView

    @classmethod
    def from_domain(
        cls,
        *,
        profile: ExerciseTargetProfile,
        exercises: tuple[ExerciseDefinition, ...],
        session_plan: SessionPlan,
    ) -> ExerciseLibraryView:
        return cls(
            profile=ExerciseTargetProfileView.from_domain(profile),
            items=tuple(ExerciseDefinitionView.from_domain(exercise) for exercise in exercises),
            session_plan=SessionPlanView.from_domain(session_plan),
        )
