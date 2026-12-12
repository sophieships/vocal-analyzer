"""The analyzer configuration of the recorded run, and the exercise catalog it draws on."""

from __future__ import annotations

from tests.helpers.exercises import exercises_by_id
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimeMetricName

ENABLED_METRICS: tuple[RealtimeMetricName, ...] = (
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
    "resonance",
)


def run_config(sample_rate_hz: int) -> RealtimeConfig:
    """Every live metric, and an exercise so the analyzer calls the scorer."""
    exercise = exercises_by_id()["constant-pitch"]
    return RealtimeConfig(
        sample_rate_hz=sample_rate_hz, enabled_metrics=ENABLED_METRICS, exercise=exercise
    )
