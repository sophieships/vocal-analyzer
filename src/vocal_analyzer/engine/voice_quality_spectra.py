"""Spectral helpers for voice-quality extraction.

Per-frame corrected H1* and residual H1* (Chai & Garellek 2022) plus the
LTAS band-stat helpers live here, split out of :mod:`voice_quality` to keep
that module focused on the public extraction API and preferred-metric
assembly. (``_ltas_spectral_slope`` stays in :mod:`voice_quality` because its
``_MIN_SLOPE_BINS`` floor is monkeypatched there by the test suite.)

:mod:`voice_quality` imports this module normally (higher-level -> helpers).
The low-level harmonic-correction and FFT-peak primitives stay in
:mod:`voice_quality`; the single helper that needs them imports them lazily
inside its body so this module has no import-time dependency on
:mod:`voice_quality`, keeping the import edge one-directional and load-order
independent.
"""

from __future__ import annotations

import logging
from math import isfinite, log10
from typing import Final

import numpy as np
import parselmouth
from parselmouth import praat

logger = logging.getLogger(__name__)

# Minimum voiced frames required for a non-degenerate OLS regression when
# computing residual H1*.  Below this count the residuals are dominated by
# noise and the metric is not reported.
_MIN_FRAMES_FOR_RESIDUAL: Final[int] = 10
# Per-frame analysis window expressed in pitch periods, clamped to a
# physically reasonable duration range.
_FRAME_PERIODS = 5
_MIN_FRAME_DURATION_S = 0.025
_MAX_FRAME_DURATION_S = 0.050


def _extract_per_frame_h1_star_and_rms(
    sound: parselmouth.Sound,
    pitch_median_hz: float,
    voiced_times: np.ndarray,
    formants_and_bandwidths: list[tuple[float | None, float | None]],
) -> tuple[np.ndarray, np.ndarray]:
    """Return per-frame corrected H1* and RMS energy (dB) arrays over voiced frames.

    Each voiced time gets a Hanning-windowed FFT frame.  H1 amplitude is
    measured at *pitch_median_hz* and corrected with the supplied (median)
    formant/bandwidth pairs via ``_correct_harmonic_amplitude``.  RMS energy
    is computed in dB (``20 * log10(rms)``).

    Frames where either H1* or RMS is non-finite are excluded, so the two
    returned arrays are always the same length and contain only finite values.
    """
    # Imported lazily to avoid an import-time cycle: ``voice_quality`` imports
    # this module at load time, and these primitives live there.
    from vocal_analyzer.engine.voice_quality import (
        _MIN_AMPLITUDE,
        _MIN_SEARCH_RADIUS_HZ,
        _SEARCH_RADIUS_RATIO,
        _correct_harmonic_amplitude,
        _peak_amplitude_db_from_fft,
    )

    samples = sound.values[0]
    sr = sound.sampling_frequency
    t_start = sound.xmin

    half_dur = (
        min(
            _MAX_FRAME_DURATION_S,
            max(_MIN_FRAME_DURATION_S, _FRAME_PERIODS / pitch_median_hz),
        )
        / 2.0
    )

    search_radius_hz = max(_MIN_SEARCH_RADIUS_HZ, pitch_median_hz * _SEARCH_RADIUS_RATIO)

    h1_star_list: list[float] = []
    rms_db_list: list[float] = []

    for t in voiced_times:
        t_f = float(t)
        start_idx = max(0, int((t_f - half_dur - t_start) * sr))
        end_idx = min(len(samples), int((t_f + half_dur - t_start) * sr))
        frame = samples[start_idx:end_idx]
        if len(frame) < 4:
            continue

        window = np.hanning(len(frame))
        windowed = frame * window

        rms = float(np.sqrt(np.mean(windowed**2)))
        if rms <= _MIN_AMPLITUDE:
            continue
        rms_db = 20.0 * log10(rms)

        fft_vals = np.fft.rfft(windowed)
        magnitudes = np.abs(fft_vals)
        freqs = np.fft.rfftfreq(len(windowed), d=1.0 / sr)

        raw_h1_db = _peak_amplitude_db_from_fft(
            magnitudes,
            freqs,
            pitch_median_hz,
            search_radius_hz,
        )
        h1_star_db = _correct_harmonic_amplitude(
            raw_h1_db,
            pitch_median_hz,
            formants_and_bandwidths,
        )

        if h1_star_db is not None and isfinite(h1_star_db) and isfinite(rms_db):
            h1_star_list.append(h1_star_db)
            rms_db_list.append(rms_db)

    return np.array(h1_star_list), np.array(rms_db_list)


def _compute_residual_h1_star(
    h1_star_values: np.ndarray,
    rms_db_values: np.ndarray,
) -> float | None:
    """Regress H1* on RMS energy and return the median residual.

    Implements the residual H1* measure from Chai & Garellek (2022): ordinary
    least-squares regression of per-frame corrected H1* on per-frame RMS
    energy, with the median of the residuals as the speaker-level summary.
    Removing the energy-dependent component yields a voice-quality indicator
    that is more robust than H1*-H2* for high-pitched voices.

    Returns ``None`` when there are too few frames (< ``_MIN_FRAMES_FOR_RESIDUAL``),
    when the regression is degenerate (rank-deficient design matrix or
    near-zero variance in RMS), or when the SVD solver fails to converge.
    """
    if len(h1_star_values) < _MIN_FRAMES_FOR_RESIDUAL:
        logger.debug(
            "Residual H1* unavailable: only %d frames (need %d).",
            len(h1_star_values),
            _MIN_FRAMES_FOR_RESIDUAL,
        )
        return None
    if np.std(rms_db_values) < 1e-6:
        logger.debug(
            "Residual H1* unavailable: near-zero RMS variance (%.2e).",
            float(np.std(rms_db_values)),
        )
        return None

    design = np.column_stack([np.ones(len(rms_db_values)), rms_db_values])
    try:
        result = np.linalg.lstsq(design, h1_star_values, rcond=None)
    except np.linalg.LinAlgError:
        logger.warning(
            "Residual H1* regression did not converge (LinAlgError).",
            exc_info=True,
        )
        return None
    coefficients = result[0]
    rank = result[2]
    if rank < 2:
        logger.debug(
            "Residual H1* unavailable: rank-deficient design matrix (rank=%d).",
            rank,
        )
        return None

    residuals = h1_star_values - design @ coefficients
    med = float(np.median(residuals))
    if not isfinite(med):
        logger.warning(
            "Residual H1* regression produced non-finite median (%.3f).",
            med,
        )
        return None
    return round(med, 2)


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
