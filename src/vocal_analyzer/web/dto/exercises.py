"""DTOs for realtime exercise library endpoints."""

from __future__ import annotations

from vocal_analyzer.exercises.library import EXERCISE_LIBRARY_SCHEMA_VERSION
from vocal_analyzer.exercises.models import ExerciseDefinition, ExerciseTargetPoint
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
    kind: str
    metric: str
    duration_s: float
    tolerance: float
    targets: tuple[ExerciseTargetPointView, ...]
    summary: str

    @classmethod
    def from_domain(cls, exercise: ExerciseDefinition) -> ExerciseDefinitionView:
        return cls(
            schema_version=exercise.schema_version,
            id=exercise.id,
            title=exercise.title,
            kind=exercise.kind,
            metric=exercise.metric,
            duration_s=exercise.duration_s,
            tolerance=exercise.tolerance,
            targets=tuple(
                ExerciseTargetPointView.from_domain(point)
                for point in exercise.targets
            ),
            summary=exercise.summary,
        )


class ExerciseLibraryView(BaseDTO):
    schema_version: str = EXERCISE_LIBRARY_SCHEMA_VERSION
    profile: ExerciseTargetProfileView
    items: tuple[ExerciseDefinitionView, ...]

    @classmethod
    def from_domain(
        cls,
        *,
        profile: ExerciseTargetProfile,
        exercises: tuple[ExerciseDefinition, ...],
    ) -> ExerciseLibraryView:
        return cls(
            profile=ExerciseTargetProfileView.from_domain(profile),
            items=tuple(
                ExerciseDefinitionView.from_domain(exercise)
                for exercise in exercises
            ),
        )
