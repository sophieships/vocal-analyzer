"""Spectral helpers for voice-quality extraction.

Experimental per-frame corrected H1* measurements plus the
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
from dataclasses import dataclass
from math import isfinite, log10

import numpy as np
import parselmouth
from parselmouth import praat

logger = logging.getLogger(__name__)

# Per-frame analysis window expressed in pitch periods, clamped to a
# physically reasonable duration range.
_FRAME_PERIODS = 5
_MIN_FRAME_DURATION_S = 0.025
_MAX_FRAME_DURATION_S = 0.050


@dataclass(frozen=True)
class H1StarFrames:
    """Experimental frame measurements with aligned input provenance."""

    h1_star_db: np.ndarray
    rms_db: np.ndarray
    times: np.ndarray
    f0_hz: np.ndarray
    formant_sources: tuple[str, ...]


def _extract_per_frame_h1_star_and_rms(
    sound: parselmouth.Sound,
    frame_f0_hz: np.ndarray,
    voiced_times: np.ndarray,
    formants_and_bandwidths: list[tuple[float | None, float | None]],
    *,
    formant: parselmouth.Formant | None = None,
) -> H1StarFrames:
    """Measure H1* at each aligned pitch-track F0, skipping nonpositive/nonfinite F0.

    The caller supplies selected (reliable/voiced) pitch candidates; rejected
    candidates must be zero or NaN. Formant values and bandwidths are read at
    each time when a formant track exists. Median pairs are used only when no
    track exists, not to replace missing measurements in an available track.
    The returned provenance is aligned with successfully measured frames.
    This experimental helper does not supply a population residual H1* metric.
    """
    if len(frame_f0_hz) != len(voiced_times):
        raise ValueError("frame F0 and time arrays must have equal length")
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

    h1_star_list: list[float] = []
    rms_db_list: list[float] = []

    times: list[float] = []
    frequencies: list[float] = []
    sources: list[str] = []
    for t, f0 in zip(voiced_times, frame_f0_hz, strict=True):
        if not isfinite(f0) or f0 <= 0 or f0 >= sr / 2:
            continue
        half_dur = min(_MAX_FRAME_DURATION_S, max(_MIN_FRAME_DURATION_S, _FRAME_PERIODS / f0)) / 2
        search_radius_hz = max(_MIN_SEARCH_RADIUS_HZ, f0 * _SEARCH_RADIUS_RATIO)
        t_f = float(t)
        pairs = formants_and_bandwidths
        source = "median"
        if formant is not None:
            pairs = [
                (formant.get_value_at_time(i, t_f), formant.get_bandwidth_at_time(i, t_f))
                for i in range(1, len(formants_and_bandwidths) + 1)
            ]
            source = "frame"
            if any(
                f is None or b is None or not isfinite(f) or not isfinite(b) or f <= 0 or b <= 0
                for f, b in pairs
            ):
                continue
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
            float(f0),
            search_radius_hz,
        )
        h1_star_db = _correct_harmonic_amplitude(
            raw_h1_db,
            float(f0),
            pairs,
            sample_rate_hz=sr,
        )

        if h1_star_db is not None and isfinite(h1_star_db) and isfinite(rms_db):
            h1_star_list.append(h1_star_db)
            rms_db_list.append(rms_db)
            times.append(t_f)
            frequencies.append(float(f0))
            sources.append(source)

    return H1StarFrames(
        np.array(h1_star_list),
        np.array(rms_db_list),
        np.array(times),
        np.array(frequencies),
        tuple(sources),
    )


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
