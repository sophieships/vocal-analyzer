"""LTAS and perturbation descriptive-measure helpers for voice quality.

Long-Term Average Spectrum (LTAS) alpha ratio / Hammarberg index plus Praat
jitter/shimmer perturbation measures live here, split out of
:mod:`voice_quality`, which keeps CPPS. All measures here are descriptive timbre and cycle-to-cycle
complements; none participates in the H1-H2 / CPPS preferred-metric ladder on
``VoiceQualityResult``.

``extract_ltas_measures`` fits the spectral slope with
``voice_quality_primitives._ltas_spectral_slope``. :mod:`voice_quality`
imports this module and re-exports its public names.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite, sqrt
from numbers import Real
from typing import Final

import numpy as np
import parselmouth
from parselmouth import praat

from vocal_analyzer.engine.constants import NARROWBAND_MAX_HZ
from vocal_analyzer.engine.voice_quality_primitives import _ltas_spectral_slope
from vocal_analyzer.engine.voice_quality_spectra import _ltas_band_max, _ltas_band_mean

logger = logging.getLogger(__name__)

# 100 Hz is Praat's default LTAS bandwidth and the convention used in the
# Sundberg / Nordenberg LTAS literature, so values stay comparable with
# published normative data.
_LTAS_BANDWIDTH_HZ: Final[float] = 100.0
_ALPHA_LOW_BAND_HZ: Final[tuple[float, float]] = (50.0, 1000.0)
_ALPHA_HIGH_BAND_HZ: Final[tuple[float, float]] = (1000.0, 5000.0)
_HAMMARBERG_LOW_BAND_HZ: Final[tuple[float, float]] = (0.0, 2000.0)
_HAMMARBERG_HIGH_BAND_HZ: Final[tuple[float, float]] = (2000.0, 5000.0)


@dataclass(frozen=True)
class LtasMeasures:
    """LTAS-derived voice-quality scalars in dB (or dB/octave for slope)."""

    alpha_ratio_db: float | None
    hammarberg_index_db: float | None
    spectral_slope_db_per_oct: float | None
    effective_bandwidth_hz: float | None = None

    def __post_init__(self) -> None:
        for name in (
            "alpha_ratio_db",
            "hammarberg_index_db",
            "spectral_slope_db_per_oct",
            "effective_bandwidth_hz",
        ):
            value = getattr(self, name)
            if value is not None and not isfinite(value):
                raise ValueError(f"{name} must be finite when provided")


@dataclass(frozen=True)
class PerturbationMeasures:
    """Cycle-to-cycle perturbation measures as descriptive percentages."""

    jitter_local_percent: float | None
    shimmer_local_percent: float | None

    def __post_init__(self) -> None:
        for name in ("jitter_local_percent", "shimmer_local_percent"):
            value = getattr(self, name)
            if value is not None and (not isfinite(value) or value < 0.0):
                raise ValueError(f"{name} must be finite and non-negative when provided")


def _effective_bandwidth_hz(
    levels_db: np.ndarray, nyquist_hz: float, duration_s: float
) -> float | None:
    """Detect a narrow channel in Praat's 100 Hz LTAS bins."""
    if nyquist_hz <= NARROWBAND_MAX_HZ:
        return nyquist_hz
    if nyquist_hz < 7000 or not np.all(np.isfinite(levels_db[20:70])):
        return None

    power = 10 ** (levels_db / 10)

    def level(start: int, stop: int) -> float:
        return float(10 * np.log10(np.mean(power[start:stop])))

    reference = level(20, 32)
    shoulder = level(32, 40)
    ceiling = min(nyquist_hz, 8000.0)
    if level(40, 46) > max(reference, shoulder) - 6:
        return ceiling

    floor = level(56, 70)
    drop = reference - floor
    edge = shoulder - floor
    deep_cutoff = drop >= 40 and edge >= 20

    # Noise after filtering can mask a deep cutoff. A flat or smoothly sloping
    # floor has little variation in either bin levels or their differences.
    # Short recordings average fewer FFT bins per 100 Hz, increasing scatter.
    tail = levels_db[56:70]
    scatter = min(np.std(tail), np.std(np.diff(tail)))
    smooth_floor = scatter < max(0.2, 0.65 / sqrt(duration_s))
    masked_cutoff = smooth_floor and drop >= 8 and level(46, 54) - floor < edge / 3
    if not (deep_cutoff or masked_cutoff):
        return ceiling

    for high in range(40, 20, -2):
        if level(high - 2, high) >= reference - 6:
            return float((high - 1) * _LTAS_BANDWIDTH_HZ)
    return None


def extract_ltas_measures(sound: parselmouth.Sound) -> LtasMeasures | None:
    """Compute LTAS alpha ratio, Hammarberg index, and spectral slope.

    Returns ``None`` when the Praat LTAS call itself raises (e.g. an
    invalid sound argument). Individual measures may still be ``None``
    when their target band exceeds Nyquist on a low-sample-rate
    recording or when an inner band/bin call fails.
    """
    nyquist_hz = sound.sampling_frequency / 2.0
    try:
        ltas = praat.call(sound, "To Ltas", _LTAS_BANDWIDTH_HZ)
    except (parselmouth.PraatError, TypeError):
        logger.warning("LTAS unavailable: To Ltas failed.", exc_info=True)
        return None

    alpha_low_db = _ltas_band_mean(ltas, _ALPHA_LOW_BAND_HZ, nyquist_hz)
    alpha_high_db = _ltas_band_mean(ltas, _ALPHA_HIGH_BAND_HZ, nyquist_hz)
    alpha_ratio_db = (
        round(alpha_high_db - alpha_low_db, 2)
        if alpha_low_db is not None and alpha_high_db is not None
        else None
    )

    hammarberg_low_db = _ltas_band_max(ltas, _HAMMARBERG_LOW_BAND_HZ, nyquist_hz)
    hammarberg_high_db = _ltas_band_max(ltas, _HAMMARBERG_HIGH_BAND_HZ, nyquist_hz)
    hammarberg_index_db = (
        round(hammarberg_low_db - hammarberg_high_db, 2)
        if hammarberg_low_db is not None and hammarberg_high_db is not None
        else None
    )

    spectral_slope_db_per_oct = _ltas_spectral_slope(ltas, nyquist_hz)

    return LtasMeasures(
        alpha_ratio_db=alpha_ratio_db,
        hammarberg_index_db=hammarberg_index_db,
        spectral_slope_db_per_oct=spectral_slope_db_per_oct,
        effective_bandwidth_hz=_effective_bandwidth_hz(
            praat.call(ltas, "To Matrix").values[0], nyquist_hz, sound.duration
        ),
    )


# Praat jitter/shimmer defaults for period and amplitude acceptance.
_PERTURBATION_MIN_PERIOD_S: Final[float] = 0.0001
_PERTURBATION_MAX_PERIOD_S: Final[float] = 0.02
_JITTER_MAX_PERIOD_FACTOR: Final[float] = 1.3
_SHIMMER_MAX_PERIOD_FACTOR: Final[float] = 1.3
_SHIMMER_MAX_AMPLITUDE_FACTOR: Final[float] = 1.6


def extract_perturbation_measures(
    sound: parselmouth.Sound,
    *,
    pitch_floor_hz: float,
    pitch_ceiling_hz: float,
) -> PerturbationMeasures | None:
    """Return local jitter and shimmer as percentages.

    These Praat perturbation measures require a usable periodic point process.
    They are reported as descriptive cycle-to-cycle acoustic cues and do not
    participate in the H1-H2 / CPPS preferred-metric ladder. When only one
    Praat measure is readable, the readable value is returned and the other
    field stays ``None``; the analyzer marks perturbation unavailable only
    when both fields are missing.
    """
    if (
        not isfinite(pitch_floor_hz)
        or not isfinite(pitch_ceiling_hz)
        or pitch_floor_hz <= 0.0
        or pitch_ceiling_hz <= pitch_floor_hz
    ):
        logger.debug(
            "Perturbation unavailable: invalid pitch bounds floor=%.3f ceiling=%.3f.",
            pitch_floor_hz,
            pitch_ceiling_hz,
        )
        return None

    try:
        point_process = praat.call(
            sound,
            "To PointProcess (periodic, cc)",
            pitch_floor_hz,
            pitch_ceiling_hz,
        )
    except (parselmouth.PraatError, TypeError):
        logger.warning(
            "Perturbation unavailable: point-process extraction failed.",
            exc_info=True,
        )
        return None

    jitter_percent = _praat_fraction_to_percent(
        lambda: praat.call(
            point_process,
            "Get jitter (local)",
            0.0,
            0.0,
            _PERTURBATION_MIN_PERIOD_S,
            _PERTURBATION_MAX_PERIOD_S,
            _JITTER_MAX_PERIOD_FACTOR,
        ),
        "jitter",
    )
    shimmer_percent = _praat_fraction_to_percent(
        lambda: praat.call(
            [sound, point_process],
            "Get shimmer (local)",
            0.0,
            0.0,
            _PERTURBATION_MIN_PERIOD_S,
            _PERTURBATION_MAX_PERIOD_S,
            _SHIMMER_MAX_PERIOD_FACTOR,
            _SHIMMER_MAX_AMPLITUDE_FACTOR,
        ),
        "shimmer",
    )
    if jitter_percent is None and shimmer_percent is None:
        return None
    return PerturbationMeasures(
        jitter_local_percent=jitter_percent,
        shimmer_local_percent=shimmer_percent,
    )


def _praat_fraction_to_percent(
    call: Callable[[], object],
    label: str,
) -> float | None:
    try:
        raw_value = call()
    except parselmouth.PraatError:
        logger.debug(
            "Perturbation %s unavailable: Praat call failed.",
            label,
            exc_info=True,
        )
        return None
    if not isinstance(raw_value, Real):
        logger.debug("Perturbation %s returned non-numeric value %r.", label, raw_value)
        return None
    try:
        value = float(raw_value)
    except (TypeError, ValueError, OverflowError):
        logger.debug(
            "Perturbation %s unavailable: Praat call failed.",
            label,
            exc_info=True,
        )
        return None
    if not isfinite(value) or value < 0.0:
        logger.debug("Perturbation %s returned unusable value %.3f.", label, value)
        return None
    return round(value * 100.0, 3)
