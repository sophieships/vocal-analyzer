"""Harmonics-to-noise ratio (HNR) extraction."""

from __future__ import annotations

import numpy as np
import parselmouth

from vocal_analyzer.models.results import HarmonicityResult


def extract_hnr(
    sound: parselmouth.Sound,
    min_pitch: float = 75.0,
) -> HarmonicityResult:
    """Extract mean harmonics-to-noise ratio.

    HNR measures voice quality — higher values indicate a clearer,
    more harmonic voice with less noise/breathiness.
    """
    harmonicity = sound.to_harmonicity_cc(minimum_pitch=min_pitch)
    hnr_values = harmonicity.values[0]

    # Filter out -200 dB values (Praat's marker for undefined/silent frames)
    valid_values = hnr_values[(hnr_values != -200.0) & np.isfinite(hnr_values)]

    if len(valid_values) == 0:
        return HarmonicityResult(mean_hnr_db=None)

    return HarmonicityResult(
        mean_hnr_db=round(float(np.mean(valid_values)), 1),
    )
