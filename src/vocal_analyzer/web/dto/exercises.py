"""DTOs for realtime exercise library endpoints."""

from __future__ import annotations

from vocal_analyzer.exercises.library import (
    EXERCISE_LIBRARY_SCHEMA_VERSION,
    SessionPlan,
    SessionStage,
)
from vocal_analyzer.exercises.models import (
    ExerciseDefinition,
    ExerciseKind,
    ExerciseMetric,
    ExerciseTargetPoint,
    StageKind,
)
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.web.dto._base import BaseDTO


class ExerciseTargetProfileView(BaseDTO):
    pitch_anchor_hz: float
    pitch_low_hz: float
    pitch_high_hz: float
    resonance_anchor_hz: float
    history_count: int

    @classmethod
    def from_domain(cls, profile: ExerciseTargetProfile) -> ExerciseTargetProfileView:
        return cls(
            pitch_anchor_hz=profile.pitch_anchor_hz,
            pitch_low_hz=profile.pitch_low_hz,
            pitch_high_hz=profile.pitch_high_hz,
            resonance_anchor_hz=profile.resonance_anchor_hz,
            history_count=profile.history_count,
        )


class ExerciseTargetPointView(BaseDTO):
    time_s: float
    value: float

    @classmethod
    def from_domain(cls, point: ExerciseTargetPoint) -> ExerciseTargetPointView:
        return cls(**point.to_dict())


class ExerciseDefinitionView(BaseDTO):
    schema_version: str
    id: str
    title: str
    scoring_enabled: bool = True
    kind: ExerciseKind
    metric: ExerciseMetric
    duration_s: float
    tolerance: float
    targets: tuple[ExerciseTargetPointView, ...]
    summary: str
    cue: str
    stage_kind: StageKind

    @classmethod
    def from_domain(cls, exercise: ExerciseDefinition) -> ExerciseDefinitionView:
        return cls(
            schema_version=exercise.schema_version,
            id=exercise.id,
            title=exercise.title,
            kind=exercise.kind,
            scoring_enabled=exercise.scoring_enabled,
            metric=exercise.metric,
            duration_s=exercise.duration_s,
            tolerance=exercise.tolerance,
            targets=tuple(ExerciseTargetPointView.from_domain(point) for point in exercise.targets),
            summary=exercise.summary,
            cue=exercise.cue,
            stage_kind=exercise.stage_kind,
        )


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
