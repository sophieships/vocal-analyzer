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
    summarize_exercise_scores,
    target_value_at,
)
from vocal_analyzer.exercises.targets import (
    DEFAULT_PITCH_ANCHOR_HZ,
    DEFAULT_RESONANCE_ANCHOR_HZ,
    ExerciseTargetProfile,
    derive_exercise_target_profile,
)

__all__ = [
    "DEFAULT_PITCH_ANCHOR_HZ",
    "DEFAULT_RESONANCE_ANCHOR_HZ",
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
    "derive_exercise_target_profile",
    "score_exercise_frame",
    "summarize_exercise_scores",
    "target_value_at",
]
