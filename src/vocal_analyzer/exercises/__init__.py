"""Guided realtime exercise contracts and scoring."""

from vocal_analyzer.exercises.library import (
    EXERCISE_LIBRARY_SCHEMA_VERSION,
    SESSION_PLAN_SCHEMA_VERSION,
    SessionPlan,
    SessionStage,
    build_exercise_library,
    build_session_plan,
)
from vocal_analyzer.exercises.models import (
    EXERCISE_SCHEMA_VERSION,
    EXERCISE_SCORE_SCHEMA_VERSION,
    EXERCISE_SUMMARY_SCHEMA_VERSION,
    ExerciseDefinition,
    ExerciseFrameScore,
    ExerciseKind,
    ExerciseMetric,
    ExerciseReasonCode,
    ExerciseSessionSummary,
    ExerciseTargetPoint,
    StageKind,
)
from vocal_analyzer.exercises.scoring import (
    score_exercise_frame,
    target_value_at,
)
from vocal_analyzer.exercises.targets import ExerciseTargetProfile, exercise_target_profile

__all__ = [
    "EXERCISE_LIBRARY_SCHEMA_VERSION",
    "EXERCISE_SCHEMA_VERSION",
    "EXERCISE_SCORE_SCHEMA_VERSION",
    "EXERCISE_SUMMARY_SCHEMA_VERSION",
    "SESSION_PLAN_SCHEMA_VERSION",
    "ExerciseDefinition",
    "ExerciseFrameScore",
    "ExerciseKind",
    "ExerciseMetric",
    "ExerciseReasonCode",
    "ExerciseSessionSummary",
    "ExerciseTargetPoint",
    "ExerciseTargetProfile",
    "SessionPlan",
    "SessionStage",
    "StageKind",
    "build_exercise_library",
    "build_session_plan",
    "exercise_target_profile",
    "score_exercise_frame",
    "target_value_at",
]
