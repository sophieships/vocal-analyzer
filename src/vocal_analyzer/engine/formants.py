"""Formant frequency extraction (F1, F2, F3).

Note: Formant values are inherently vowel-dependent. Whole-recording medians
provide a rough directional indicator of vocal tract resonance, not a precise
measurement. For more reliable formant analysis, record sustained vowels
(e.g., a steady "ahhh" sound).
"""

from __future__ import annotations

import math

import numpy as np
import parselmouth

from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.models.results import FormantResult


def extract_formants(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    max_formant: float = 5500.0,
    max_number_of_formants: int = 5,
) -> FormantResult:
    """Extract median F1, F2, F3 over voiced frames.

    Uses the Burg method for formant estimation. Only samples at time points
    where voicing was detected (from pitch analysis) to avoid noise from
    unvoiced segments.

    Args:
        sound: The audio to analyze.
        voiced_info: Voiced frame timestamps from pitch extraction.
        max_formant: Maximum formant frequency. 5500 Hz is appropriate for
            voice feminization analysis. Use 5000 Hz for typical male voice.
        max_number_of_formants: Number of formants to track.
    """
    formant = sound.to_formant_burg(
        maximum_formant=max_formant,
        max_number_of_formants=max_number_of_formants,
    )

    if len(voiced_info.voiced_times) == 0:
        return FormantResult(
            f1_median=0.0,
            f2_median=0.0,
            f3_median=0.0,
            num_voiced_frames=0,
        )

    # Sample formant values only at voiced time points
    f1_values = []
    f2_values = []
    f3_values = []

    for t in voiced_info.voiced_times:
        f1 = formant.get_value_at_time(1, t)
        f2 = formant.get_value_at_time(2, t)
        f3 = formant.get_value_at_time(3, t)

        if not math.isnan(f1):
            f1_values.append(f1)
        if not math.isnan(f2):
            f2_values.append(f2)
        if not math.isnan(f3):
            f3_values.append(f3)

    return FormantResult(
        f1_median=round(float(np.median(f1_values)), 1) if f1_values else 0.0,
        f2_median=round(float(np.median(f2_values)), 1) if f2_values else 0.0,
        f3_median=round(float(np.median(f3_values)), 1) if f3_values else 0.0,
        num_voiced_frames=len(voiced_info.voiced_times),
    )
