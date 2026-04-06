"""Intensity extraction helpers.

The mean intensity reported here comes from Praat's ``Sound.to_intensity`` and
is useful for relative within-tool comparisons only. It is not calibrated SPL.
"""

from __future__ import annotations

from math import isfinite

import parselmouth

from vocal_analyzer.models.results import IntensityResult


def extract_intensity(
    sound: parselmouth.Sound,
    *,
    min_pitch: float,
) -> IntensityResult:
    """Extract mean finite intensity from Praat's uncalibrated dB-like contour."""
    intensity = sound.to_intensity(minimum_pitch=min_pitch)
    values = [float(value) for value in intensity.values[0] if isfinite(value)]
    mean_db = round(sum(values) / len(values), 2) if values else None
    return IntensityResult(mean_db=mean_db)
