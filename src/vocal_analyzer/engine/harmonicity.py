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

    Higher values mean more periodic voicing with less noise or breathiness.
    A higher pitch usually raises it.
    """
    return HarmonicityResult(mean_hnr_db=core.hnr_db(*pcm(sound), min_pitch=min_pitch))
