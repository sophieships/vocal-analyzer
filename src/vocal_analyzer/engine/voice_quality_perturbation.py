"""LTAS channel diagnostics and local cycle perturbation."""

from dataclasses import dataclass
from math import isfinite

import parselmouth

from vocal_analyzer.engine.pitch import PitchFrameTrack
from vocal_analyzer.engine.saved import core, pcm
from vocal_analyzer.engine.saved_stage2 import stage2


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


def extract_ltas_measures(sound: parselmouth.Sound) -> LtasMeasures | None:
    result = core.ltas(*pcm(sound))
    if result is None:
        return None
    return LtasMeasures(
        alpha_ratio_db=result["alpha_ratio_db"],
        hammarberg_index_db=result["hammarberg_index_db"],
        spectral_slope_db_per_oct=result["spectral_slope_db_per_oct"],
        effective_bandwidth_hz=stage2(
            "bandwidth",
            result["band_power"],
            rate=sound.sampling_frequency,
            duration=sound.duration,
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
