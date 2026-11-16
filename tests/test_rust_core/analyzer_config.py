"""The analyzer configuration of the recorded run, and the exercise catalog it draws on."""

from __future__ import annotations

from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.models import ExerciseDefinition
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.models.profiles import FEMININE_REFERENCE
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimeMetricName

ENABLED_METRICS: tuple[RealtimeMetricName, ...] = (
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
    "resonance",
)


def exercise_library(low: float, anchor: float, high: float) -> dict[str, ExerciseDefinition]:
    """The catalog on a profile (resonance anchor 1120 Hz), by exercise id."""
    profile = ExerciseTargetProfile(
        pitch_anchor_hz=anchor,
        pitch_low_hz=low,
        pitch_high_hz=high,
        resonance_anchor_hz=1120.0,
        history_count=2,
    )
    return {item.id: item for item in build_exercise_library(profile, FEMININE_REFERENCE)}


def run_config(sample_rate_hz: int) -> RealtimeConfig:
    """Every live metric, and an exercise so the analyzer calls the scorer."""
    exercise = exercise_library(150.0, 180.0, 220.0)["constant-pitch"]
    return RealtimeConfig(
        sample_rate_hz=sample_rate_hz, enabled_metrics=ENABLED_METRICS, exercise=exercise
    )
