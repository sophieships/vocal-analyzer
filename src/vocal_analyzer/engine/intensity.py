"""Relative intensity on a centered pitch-dependent frame grid."""

from dataclasses import dataclass

import numpy as np
import parselmouth

from vocal_analyzer.engine.saved import core, pcm
from vocal_analyzer.engine.saved_stage2 import stage2
from vocal_analyzer.models.results import IntensityResult


@dataclass(frozen=True)
class IntensityTrack:
    mean_db: float | None
    first_time_s: float
    step_s: float
    values_db: np.ndarray

    def get_value(self, time: float) -> float:
        position = (time - self.first_time_s) / self.step_s
        lower = int(np.floor(position))
        if not 0 <= position <= len(self.values_db) - 1:
            return float("nan")
        start = self.values_db[lower]
        return float(
            start
            + (position - lower) * (self.values_db[min(lower + 1, len(self.values_db) - 1)] - start)
        )


def intensity_track(sound: parselmouth.Sound, min_pitch: float) -> IntensityTrack:
    data = core.intensity(*pcm(sound), min_pitch=min_pitch)
    return IntensityTrack(
        data["mean_db"],
        sound.xmin + data["first_time_s"],
        data["step_s"],
        np.asarray(data["values_db"]),
    )


def extract_intensity(sound: parselmouth.Sound, *, min_pitch: float) -> IntensityResult:
    samples, rate = pcm(sound)
    return IntensityResult(mean_db=stage2("intensity", samples, rate=rate, floor=min_pitch))
