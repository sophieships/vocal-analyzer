"""Harmonics-to-noise ratio (HNR) extraction."""

from __future__ import annotations

import parselmouth

from vocal_analyzer.engine.saved import core, pcm
from vocal_analyzer.models.results import HarmonicityResult


def extract_hnr(
    sound: parselmouth.Sound,
    min_pitch: float = 75.0,
) -> HarmonicityResult:
    """Extract mean harmonics-to-noise ratio.

    HNR measures voice quality — higher values indicate a clearer,
    more harmonic voice with less noise/breathiness.
    """
    return HarmonicityResult(mean_hnr_db=core.hnr_db(*pcm(sound), min_pitch=min_pitch))
