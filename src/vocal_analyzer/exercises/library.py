"""Built-in guided exercise library."""

from __future__ import annotations

from typing import Final

from vocal_analyzer.exercises.models import ExerciseDefinition, ExerciseTargetPoint
from vocal_analyzer.exercises.targets import ExerciseTargetProfile

EXERCISE_LIBRARY_SCHEMA_VERSION: Final[str] = "exercise-library-v1"


def build_exercise_library(
    profile: ExerciseTargetProfile,
) -> tuple[ExerciseDefinition, ...]:
    """Return adaptive exercises materialized from a user's own history profile."""
    anchor = profile.pitch_anchor_hz
    low = profile.pitch_low_hz
    high = profile.pitch_high_hz
    mid_high = anchor + ((high - anchor) * 0.6)
    resonance = profile.resonance_anchor_hz
    return (
        ExerciseDefinition(
            id="constant-pitch",
            title="Constant Pitch",
            kind="constant_pitch",
            metric="pitch_hz",
            duration_s=8.0,
            tolerance=12.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(8.0, anchor)),
            summary="Hold a steady pitch near your recent median.",
        ),
        ExerciseDefinition(
            id="pitch-glide",
            title="Pitch Glide",
            kind="pitch_glide",
            metric="pitch_hz",
            duration_s=8.0,
            tolerance=18.0,
            targets=(ExerciseTargetPoint(0.0, low), ExerciseTargetPoint(8.0, high)),
            summary="Glide across your recent comfortable pitch span.",
        ),
        ExerciseDefinition(
            id="pitch-stair",
            title="Pitch Stair",
            kind="pitch_stair",
            metric="pitch_hz",
            duration_s=10.0,
            tolerance=16.0,
            targets=(
                ExerciseTargetPoint(0.0, low),
                ExerciseTargetPoint(2.5, anchor),
                ExerciseTargetPoint(5.0, high),
                ExerciseTargetPoint(7.5, anchor),
                ExerciseTargetPoint(10.0, low),
            ),
            summary="Step between low, middle, and high targets.",
        ),
        ExerciseDefinition(
            id="chant",
            title="Chant",
            kind="chant",
            metric="pitch_hz",
            duration_s=10.0,
            tolerance=10.0,
            targets=(ExerciseTargetPoint(0.0, anchor), ExerciseTargetPoint(10.0, anchor)),
            summary="Keep the tone narrow around your recent pitch anchor.",
        ),
        ExerciseDefinition(
            id="intonation-arc",
            title="Intonation Arc",
            kind="intonation",
            metric="pitch_hz",
            duration_s=9.0,
            tolerance=16.0,
            targets=(
                ExerciseTargetPoint(0.0, anchor),
                ExerciseTargetPoint(3.0, mid_high),
                ExerciseTargetPoint(6.0, anchor),
                ExerciseTargetPoint(9.0, high),
            ),
            summary="Practice a small phrase-like pitch arc.",
        ),
        ExerciseDefinition(
            id="resonance-target",
            title="Resonance Target",
            kind="resonance_target",
            metric="formant_dispersion_hz",
            duration_s=10.0,
            tolerance=90.0,
            targets=(
                ExerciseTargetPoint(0.0, resonance),
                ExerciseTargetPoint(10.0, resonance),
            ),
            summary="Track the live resonance proxy near your recent baseline.",
        ),
    )
