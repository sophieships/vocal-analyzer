"""Adaptive exercise target derivation from the user's own history."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Literal, TypeAlias

from vocal_analyzer.models.results import AnalysisResult

MIN_PITCH_TARGET_HZ: Final[float] = 60.0
MAX_PITCH_TARGET_HZ: Final[float] = 700.0


PitchAnchorSource: TypeAlias = Literal["default", "history", "saved", "assessment"]


@dataclass(frozen=True)
class ExerciseTargetProfile:
    """User-specific anchors used to materialize exercise definitions."""

    pitch_anchor_hz: float
    pitch_low_hz: float
    pitch_high_hz: float
    history_count: int
    pitch_anchor_source: PitchAnchorSource = "default"

    def to_dict(self) -> dict[str, float | int | str]:
        return {
            "pitch_anchor_hz": self.pitch_anchor_hz,
            "pitch_low_hz": self.pitch_low_hz,
            "pitch_high_hz": self.pitch_high_hz,
            "history_count": self.history_count,
            "pitch_anchor_source": self.pitch_anchor_source,
        }


def exercise_target_profile(
    results: Iterable[AnalysisResult],
    *,
    saved_pitch_anchor_hz: float | None = None,
) -> ExerciseTargetProfile:
    """Send only the selected pitch summaries and practice override to the shared core."""
    if sys.platform == "emscripten":
        from __main__ import _exercise_target_profile_json as exercise_target_profile_json
    else:
        from vocal_analyzer_core import exercise_target_profile_json

    pitches = [
        {"median": result.pitch.median, "min": result.pitch.min, "max": result.pitch.max}
        for result in results
    ]
    request = json.dumps({"pitches": pitches, "saved_pitch_anchor_hz": saved_pitch_anchor_hz})
    return ExerciseTargetProfile(**json.loads(exercise_target_profile_json(request)))
