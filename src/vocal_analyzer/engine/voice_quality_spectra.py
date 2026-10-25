"""LTAS band-stat helpers for voice-quality extraction."""

from __future__ import annotations

import logging
from math import isfinite

import parselmouth
from parselmouth import praat

logger = logging.getLogger(__name__)


def _ltas_band_mean(
    ltas: parselmouth.Data,
    band_hz: tuple[float, float],
    nyquist_hz: float,
) -> float | None:
    low, high = band_hz
    if high > nyquist_hz:
        return None
    try:
        value = praat.call(ltas, "Get mean", low, high, "energy")
    except parselmouth.PraatError:
        logger.warning(
            "LTAS band mean failed for [%g, %g] Hz.",
            low,
            high,
            exc_info=True,
        )
        return None
    if value is None or not isfinite(value):
        logger.debug(
            "LTAS band mean returned non-finite value %r for [%g, %g] Hz.",
            value,
            low,
            high,
        )
        return None
    return float(value)


def _ltas_band_max(
    ltas: parselmouth.Data,
    band_hz: tuple[float, float],
    nyquist_hz: float,
) -> float | None:
    low, high = band_hz
    if high > nyquist_hz:
        return None
    try:
        value = praat.call(ltas, "Get maximum", low, high, "Parabolic")
    except parselmouth.PraatError:
        logger.warning(
            "LTAS band maximum failed for [%g, %g] Hz.",
            low,
            high,
            exc_info=True,
        )
        return None
    if value is None or not isfinite(value):
        logger.debug(
            "LTAS band max returned non-finite value %r for [%g, %g] Hz.",
            value,
            low,
            high,
        )
        return None
    return float(value)
