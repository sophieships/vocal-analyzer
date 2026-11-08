"""F0 reference frames from a raw electroglottograph (EGG) signal.

Two independent readings of the same band-passed EGG channel: cycle F0 from the
peaks of its derivative (dEGG, one peak per glottal closure) and Praat's
autocorrelation pitch. A frame is reference only where both read voiced within
``tolerance_cents`` of each other, or both read unvoiced; every other frame is
ambiguous (NaN) and carries no reference. The agreed value is the dEGG reading.

Callers choose the frame times (PTDB-TUG REF frame centres, a 10 ms grid shifted
onto the EGG clock), so the same method serves every corpus. ``egg_f0_parameters``
goes into each consumer's provenance.

scipy is imported inside the two functions that filter and pick peaks. It is a
dev-only dependency, and the installed web app imports this module through the
benchmark runner (``run`` -> ``svd_reference``) without deriving any reference.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import parselmouth

from benchmarks.validation.reference_tracks import DEFAULT_AGREEMENT_CENTS, Track, agreement_labels
from benchmarks.validation.reference_tracks import nearest_frame_values as sample_track

EGG_F0_METHOD = "egg_f0_degg_praat_agreement_v2"
EGG_FLOOR_HZ = 50.0
# Saarbrücken sustained high vowels and glides reach about 1 kHz.
EGG_CEILING_HZ = 1200.0
# The band-pass removes laryngograph baseline drift (larynx height, electrode contact)
# below voice F0 and the wideband noise that differentiation amplifies above it. On
# PTDB-TUG LAR files a 4 kHz upper edge left secondary peaks; 1 kHz kept one per cycle
# but loses a 1.15 kHz fundamental, and 1.5 kHz keeps both.
EGG_HIGHPASS_HZ = 20.0
EGG_LOWPASS_HZ = 1500.0
# Cycles whose midpoints fall within half this window of a frame time vote for its F0;
# 32 ms matches the PTDB-TUG REF analysis window.
CYCLE_WINDOW_S = 0.032
# A dEGG peak counts as a closure when it reaches RELATIVE_PEAK_HEIGHT of the largest
# peak within two floor periods, and GLOBAL_PEAK_HEIGHT of the recording's 99.9th
# percentile of dEGG, which keeps noise in silent stretches out.
RELATIVE_PEAK_HEIGHT = 0.5
GLOBAL_PEAK_HEIGHT = 0.15
PRAAT_TIME_STEP_S = 0.005


@dataclass(frozen=True)
class EggReference:
    """EGG readings at caller-chosen frame times, plus the closures behind them."""

    times_s: np.ndarray
    # Agreed dEGG F0 in Hz, 0 where both readings are unvoiced, NaN where ambiguous.
    f0_hz: np.ndarray
    degg_f0_hz: np.ndarray
    praat_f0_hz: np.ndarray
    closure_times_s: np.ndarray
    polarity: int


def egg_f0_parameters(tolerance_cents: float = DEFAULT_AGREEMENT_CENTS) -> dict[str, object]:
    """Return the method name and parameters for provenance."""
    return {
        "method": EGG_F0_METHOD,
        "floor_hz": EGG_FLOOR_HZ,
        "ceiling_hz": EGG_CEILING_HZ,
        "band_pass": "4th-order Butterworth, zero-phase",
        "highpass_hz": EGG_HIGHPASS_HZ,
        "lowpass_hz": EGG_LOWPASS_HZ,
        "polarity": "sign of the larger 99.9th-percentile dEGG extreme",
        "relative_peak_height": RELATIVE_PEAK_HEIGHT,
        "relative_peak_window_s": 2.0 / EGG_FLOOR_HZ,
        "global_peak_height": GLOBAL_PEAK_HEIGHT,
        "min_closure_spacing_s": 1.0 / EGG_CEILING_HZ,
        "cycle_window_s": CYCLE_WINDOW_S,
        "cycle_f0": "median of in-range cycles whose midpoints fall in the window",
        "praat_pitch": "to_pitch_ac very_accurate on the band-passed EGG, floor to ceiling",
        "praat_time_step_s": PRAAT_TIME_STEP_S,
        "agreement_cents": tolerance_cents,
        "reference_value": "dEGG cycle F0 where both readings agree",
    }


def band_passed(samples: np.ndarray, sample_rate: float) -> np.ndarray:
    """Return the EGG with drift below voice F0 and noise above the dEGG band removed."""
    from scipy.signal import butter, sosfiltfilt

    band = [EGG_HIGHPASS_HZ, min(EGG_LOWPASS_HZ, 0.45 * sample_rate)]
    sos = butter(4, band, "bandpass", fs=sample_rate, output="sos")
    return sosfiltfilt(sos, np.asarray(samples, dtype=float))


def closure_polarity(filtered: np.ndarray) -> int:
    """Return +1 or -1: the dEGG sign whose extreme is sharper marks closure."""
    degg = np.diff(filtered)
    if degg.size == 0:
        return 1
    return -1 if np.percentile(-degg, 99.9) > np.percentile(degg, 99.9) else 1


def closure_instants(
    samples: np.ndarray, sample_rate: float, *, polarity: int | None = None
) -> np.ndarray:
    """Return glottal-closure times in seconds from dEGG peaks.

    ``polarity`` defaults to the signal's own (``closure_polarity``); laryngograph
    wiring differs between corpora, and CMU ARCTIC slt is inverted.
    """
    filtered = band_passed(samples, sample_rate)
    sign = closure_polarity(filtered) if polarity is None else polarity
    return _degg_closures(filtered, sample_rate, sign)


def _degg_closures(filtered: np.ndarray, sample_rate: float, polarity: int) -> np.ndarray:
    from scipy.ndimage import maximum_filter1d
    from scipy.signal import find_peaks

    degg = polarity * np.diff(filtered)
    if degg.size == 0:
        return np.empty(0)
    level = float(np.percentile(degg, 99.9))
    if level <= 0.0:
        return np.empty(0)
    local_max = maximum_filter1d(degg, size=max(1, int(2 * sample_rate / EGG_FLOOR_HZ)))
    peaks, _ = find_peaks(degg, distance=max(1, int(sample_rate / EGG_CEILING_HZ)))
    keep = (degg[peaks] >= RELATIVE_PEAK_HEIGHT * local_max[peaks]) & (
        degg[peaks] >= GLOBAL_PEAK_HEIGHT * level
    )
    # diff() shifts by half a sample; the closure lies between samples i and i + 1.
    return (peaks[keep] + 0.5) / sample_rate


def cycle_f0(closures_s: np.ndarray, times_s: np.ndarray) -> np.ndarray:
    """Return per-frame F0 as the median of in-range cycles near each frame; 0 when none.

    ``closures_s`` may be any cycle marks, such as a corpus's pitchmarks.
    """
    closures = np.asarray(closures_s, dtype=float)
    times = np.asarray(times_s, dtype=float)
    out = np.zeros(times.shape)
    if closures.size < 2:
        return out
    periods = np.diff(closures)
    valid = (periods >= 1.0 / EGG_CEILING_HZ) & (periods <= 1.0 / EGG_FLOOR_HZ)
    midpoints = (closures[:-1] + periods / 2)[valid]
    f0 = 1.0 / periods[valid]
    half = CYCLE_WINDOW_S / 2
    left = np.searchsorted(midpoints, times - half, side="left")
    right = np.searchsorted(midpoints, times + half, side="right")
    for index, (start, stop) in enumerate(zip(left, right, strict=True)):
        if stop > start:
            out[index] = float(np.median(f0[start:stop]))
    return out


def praat_egg_f0(filtered: np.ndarray, sample_rate: float, times_s: np.ndarray) -> np.ndarray:
    """Return Praat autocorrelation F0 of a band-passed EGG at ``times_s``; 0 unvoiced."""
    sound = parselmouth.Sound(filtered, sampling_frequency=sample_rate)
    pitch = sound.to_pitch_ac(
        time_step=PRAAT_TIME_STEP_S,
        pitch_floor=EGG_FLOOR_HZ,
        pitch_ceiling=EGG_CEILING_HZ,
        very_accurate=True,
    )
    track = Track(pitch.xs(), np.nan_to_num(pitch.selected_array["frequency"], nan=0.0))
    return sample_track(track, np.asarray(times_s, dtype=float))


def egg_reference(
    samples: np.ndarray,
    sample_rate: float,
    times_s: np.ndarray,
    tolerance_cents: float = DEFAULT_AGREEMENT_CENTS,
) -> EggReference:
    """Return the EGG reference at ``times_s`` (seconds on the EGG clock)."""
    times = np.asarray(times_s, dtype=float)
    filtered = band_passed(samples, sample_rate)
    polarity = closure_polarity(filtered)
    closures = _degg_closures(filtered, sample_rate, polarity)
    degg = cycle_f0(closures, times)
    praat = praat_egg_f0(filtered, sample_rate, times)
    return EggReference(
        times_s=times,
        f0_hz=agreement_labels(degg, praat, tolerance_cents),
        degg_f0_hz=degg,
        praat_f0_hz=praat,
        closure_times_s=closures,
        polarity=polarity,
    )
