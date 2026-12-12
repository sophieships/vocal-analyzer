"""LTAS channel diagnostics and local cycle perturbation."""

from dataclasses import dataclass
from math import isfinite, sqrt

import numpy as np
import parselmouth

from vocal_analyzer.engine.constants import NARROWBAND_MAX_HZ
from vocal_analyzer.engine.pitch import PitchFrameTrack
from vocal_analyzer.engine.saved import core, pcm

_LTAS_BANDWIDTH_HZ = 100.0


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
    """Detect a narrow channel in 100 Hz LTAS bins."""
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
    result = core.ltas(*pcm(sound))
    if result is None:
        return None
    levels = 10 * np.log10(np.maximum(result["band_power"], 4e-38))
    return LtasMeasures(
        alpha_ratio_db=result["alpha_ratio_db"],
        hammarberg_index_db=result["hammarberg_index_db"],
        spectral_slope_db_per_oct=result["spectral_slope_db_per_oct"],
        effective_bandwidth_hz=_effective_bandwidth_hz(
            levels, sound.sampling_frequency / 2, sound.duration
        ),
    )


def extract_perturbation_measures(
    sound: parselmouth.Sound, track: PitchFrameTrack
) -> PerturbationMeasures | None:
    if len(track.times_s) < 2:
        return None
    result = core.perturbation(
        *pcm(sound),
        track.frequencies_hz,
        float(track.times_s[0] - sound.xmin),
        float(track.times_s[1] - track.times_s[0]),
    )
    if all(value is None for value in result.values()):
        return None
    return PerturbationMeasures(**result)
