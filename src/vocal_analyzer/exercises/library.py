"""Installed host adapter for the shared Practice library."""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from vocal_analyzer.exercises.targets import pitch_summaries
from vocal_analyzer.models.profiles import VoiceGoalProfile
from vocal_analyzer.models.results import AnalysisResult


def exercise_library(
    results: Iterable[AnalysisResult],
    goal: VoiceGoalProfile,
    *,
    pitch_anchor_hz: float | None = None,
) -> dict[str, Any]:
    from vocal_analyzer_core import exercise_library_json

    request = {
        "key": goal.key,
        "overrides": {
            metric: {"low": band.low, "high": band.high}
            for metric, band in goal.target_bands.items()
        },
        "pitches": pitch_summaries(results),
        "saved_pitch_anchor_hz": pitch_anchor_hz,
    }
    library: dict[str, Any] = json.loads(exercise_library_json(json.dumps(request)))
    return library
