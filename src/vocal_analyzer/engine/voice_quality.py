"""Voice-quality extraction: CPPS here, the rest in sibling modules.

Current source-quality measures use harmonic-amplitude differences with optional
formant correction. They do not model nasal pole-zero effects, so Simpson
(2012) remains an important limitation when interpreting H1/H2-derived values.

CPPS (smoothed cepstral peak prominence) measures vocal periodicity/clarity
via the cepstral domain (Hillenbrand & Houde 1996; Heman-Ackah et al. 2003).
It is more robust to recording conditions than H1-H2-based measures (Bridge2AI
Voice Consortium, Awan et al. 2024).

The correction-stage assembly (formant-corrected H1-H2/H1-A3,
preferred-metric selection) is in ``voice_quality_correction``; the LTAS and
perturbation measures are in ``voice_quality_perturbation``; the experimental
per-frame H1* helper is in ``voice_quality_spectra``. The low-level
harmonic-correction, FFT-peak and LTAS-slope primitives all three use are in
``voice_quality_primitives``. This module keeps CPPS and re-exports the
public entry points of the sibling modules.
"""

from __future__ import annotations

import logging
from math import isfinite
from typing import Final

import parselmouth
from parselmouth import praat

from vocal_analyzer.engine.voice_quality_correction import extract_corrected_voice_quality
from vocal_analyzer.engine.voice_quality_perturbation import (
    LtasMeasures,
    PerturbationMeasures,
    extract_ltas_measures,
    extract_perturbation_measures,
)
from vocal_analyzer.engine.voice_quality_spectra import (
    _extract_per_frame_h1_star_and_rms,
)

# ``__all__`` lists the locally defined ``extract_cpps`` and the names
# re-exported from the sibling modules, which marks those imports as
# intentional re-exports. ``_extract_per_frame_h1_star_and_rms`` is included
# because the test suite imports and patches it here.
__all__ = [
    "LtasMeasures",
    "PerturbationMeasures",
    "_extract_per_frame_h1_star_and_rms",
    "extract_corrected_voice_quality",
    "extract_cpps",
    "extract_ltas_measures",
    "extract_perturbation_measures",
]

logger = logging.getLogger(__name__)


# ── CPPS (smoothed cepstral peak prominence) ─────────────────────────
#
# Praat's "Get CPPS" parameters (Hillenbrand & Houde 1996, smoothed
# variant by Heman-Ackah et al. 2003; parameter standardization per the
# 2026 audit §3 citing Buckley, Abur & Stepp 2023):
#   pitch_floor/ceiling:        quefrency search band for the cepstral peak
#   time_averaging_window:      0.01 s  — audit recommendation (was 0.02)
#   quefrency_averaging_window: 0.001 s — audit recommendation (was 0.0005)
#   tolerance:                  0.05 (fraction around the peak)
#   trend_line:                 "Exponential decay" with "Robust slow" fit
#
# The audit warns that CPPS values range roughly 6-19 dB depending on
# these windows, so aligning with the literature-standard settings keeps
# our values comparable with published normative data. This change
# re-blesses all committed benchmark baselines — see the accompanying
# bench commit for baseline updates.
_CPPS_PITCH_FLOOR_HZ: Final[float] = 60.0
_CPPS_PITCH_CEILING_HZ: Final[float] = 330.0
_CPPS_TIME_AVERAGING_WINDOW: Final[float] = 0.01
_CPPS_QUEFRENCY_AVERAGING_WINDOW: Final[float] = 0.001
_CPPS_TOLERANCE: Final[float] = 0.05


def extract_cpps(
    sound: parselmouth.Sound,
) -> float | None:
    """Return smoothed cepstral peak prominence (CPPS) in dB.

    CPPS measures vocal periodicity — higher values indicate clearer,
    more periodic voicing.  Normative range for healthy voice is roughly
    13-18 dB (Hillenbrand & Houde 1996); breathy or dysphonic voices
    score lower.

    Returns ``None`` when the Praat cepstral pipeline fails (e.g. silent
    or very short audio).
    """
    try:
        cepstrogram = praat.call(
            sound,
            "To PowerCepstrogram",
            _CPPS_PITCH_FLOOR_HZ,
            0.002,
            5000.0,
            50,
        )
        cpps_db: float = praat.call(
            cepstrogram,
            "Get CPPS",
            True,  # subtract tilt before smoothing
            _CPPS_TIME_AVERAGING_WINDOW,
            _CPPS_QUEFRENCY_AVERAGING_WINDOW,
            _CPPS_PITCH_FLOOR_HZ,
            _CPPS_PITCH_CEILING_HZ,
            _CPPS_TOLERANCE,
            "Parabolic",
            0.001,  # trend line quefrency range floor (s)
            0.0,  # trend line quefrency range ceiling (0 = Nyquist)
            "Exponential decay",
            "Robust",
        )
    except (parselmouth.PraatError, TypeError, ValueError, OverflowError):
        logger.warning(
            "CPPS extraction failed.",
            exc_info=True,
        )
        return None

    if not isfinite(cpps_db):
        logger.debug("CPPS is non-finite (%.3f); returning None.", cpps_db)
        return None
    if cpps_db <= 0.0:
        logger.debug("CPPS is non-positive (%.3f); returning None.", cpps_db)
        return None
    return round(cpps_db, 2)
