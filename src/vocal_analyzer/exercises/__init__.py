"""Guided realtime exercise contracts and scoring."""

from vocal_analyzer.exercises.library import (
    EXERCISE_LIBRARY_SCHEMA_VERSION,
    build_exercise_library,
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
    "ExerciseDefinition",
    "ExerciseFrameScore",
    "ExerciseKind",
    "ExerciseMetric",
    "ExerciseReasonCode",
    "ExerciseSessionSummary",
    "ExerciseTargetPoint",
    "ExerciseTargetProfile",
    "build_exercise_library",
    "derive_exercise_target_profile",
    "score_exercise_frame",
    "summarize_exercise_scores",
    "target_value_at",
]
