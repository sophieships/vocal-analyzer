"""F0 reference frames from a raw electroglottograph (EGG) signal.

Two independent readings of the same EGG channel: cycle F0 from the peaks of its
derivative (dEGG, one peak per glottal closure) and Praat's autocorrelation pitch on
the EGG waveform. A frame is reference only where both read voiced within
``tolerance_cents`` of each other, or both read unvoiced; every other frame is
ambiguous (NaN) and carries no reference. The agreed value is the dEGG reading.
"""

from __future__ import annotations

import numpy as np
import parselmouth
from scipy.ndimage import maximum_filter1d
from scipy.signal import butter, find_peaks, sosfiltfilt

from benchmarks.neural_pitch import DEFAULT_AGREEMENT_CENTS, Track, agreement_labels
from benchmarks.neural_pitch import nearest_frame_values as sample_track

EGG_F0_METHOD = "egg_f0_degg_praat_agreement_v1"
EGG_FLOOR_HZ = 50.0
EGG_CEILING_HZ = 600.0
# The band-pass removes laryngograph baseline drift (larynx height, electrode contact)
# below voice F0 and the wideband noise that differentiation amplifies above it. On
# PTDB-TUG LAR files a 4 kHz upper edge left secondary peaks; 1 kHz kept one per cycle.
EGG_HIGHPASS_HZ = 20.0
EGG_LOWPASS_HZ = 1000.0
# Cycles whose midpoints fall within half this window of a frame time vote for its F0;
# 32 ms matches the PTDB-TUG REF analysis window.
CYCLE_WINDOW_S = 0.032
# A dEGG peak counts as a closure when it reaches this share of the largest peak within
# two floor periods, and stands above the noise floor by NOISE_GATE robust deviations.
RELATIVE_PEAK_HEIGHT = 0.5
NOISE_GATE = 4.0


def egg_f0_parameters(tolerance_cents: float = DEFAULT_AGREEMENT_CENTS) -> dict[str, object]:
    """Return the method name and parameters for provenance."""
    return {
        "method": EGG_F0_METHOD,
        "floor_hz": EGG_FLOOR_HZ,
        "ceiling_hz": EGG_CEILING_HZ,
        "highpass_hz": EGG_HIGHPASS_HZ,
        "lowpass_hz": EGG_LOWPASS_HZ,
        "cycle_window_s": CYCLE_WINDOW_S,
        "relative_peak_height": RELATIVE_PEAK_HEIGHT,
        "noise_gate": NOISE_GATE,
        "agreement_cents": tolerance_cents,
    }


def closure_instants(samples: np.ndarray, sample_rate: float, *, polarity: int = 1) -> np.ndarray:
    """Return glottal-closure times in seconds from dEGG peaks of the given polarity."""
    band = [EGG_HIGHPASS_HZ, min(EGG_LOWPASS_HZ, 0.45 * sample_rate)]
    sos = butter(4, band, "bandpass", fs=sample_rate, output="sos")
    degg = polarity * np.diff(sosfiltfilt(sos, np.asarray(samples, dtype=float)))
    if degg.size == 0:
        return np.empty(0)
    noise = 1.4826 * float(np.median(np.abs(degg - np.median(degg))))
    local_max = maximum_filter1d(degg, size=max(1, int(2 * sample_rate / EGG_FLOOR_HZ)))
    peaks, _ = find_peaks(degg, distance=max(1, int(sample_rate / EGG_CEILING_HZ)))
    keep = (degg[peaks] >= RELATIVE_PEAK_HEIGHT * local_max[peaks]) & (
        degg[peaks] > NOISE_GATE * noise
    )
    # diff() shifts by half a sample; the closure lies between samples i and i + 1.
    return (peaks[keep] + 0.5) / sample_rate


def cycle_f0(closures_s: np.ndarray, times_s: np.ndarray) -> np.ndarray:
    """Return per-frame F0 as the median of in-range cycles near each frame; 0 when none."""
    periods = np.diff(closures_s)
    valid = (periods >= 1.0 / EGG_CEILING_HZ) & (periods <= 1.0 / EGG_FLOOR_HZ)
    midpoints = (closures_s[:-1] + periods / 2)[valid]
    f0 = 1.0 / periods[valid]
    out = np.zeros(len(times_s))
    half = CYCLE_WINDOW_S / 2
    left = np.searchsorted(midpoints, np.asarray(times_s) - half, side="left")
    right = np.searchsorted(midpoints, np.asarray(times_s) + half, side="right")
    for index, (start, stop) in enumerate(zip(left, right, strict=True)):
        if stop > start:
            out[index] = float(np.median(f0[start:stop]))
    return out


def praat_egg_f0(samples: np.ndarray, sample_rate: float, times_s: np.ndarray) -> np.ndarray:
    """Return Praat autocorrelation F0 of the EGG waveform sampled at ``times_s``; 0 unvoiced."""
    sound = parselmouth.Sound(np.asarray(samples, dtype=float), sampling_frequency=sample_rate)
    pitch = sound.to_pitch_ac(
        time_step=0.01,
        pitch_floor=EGG_FLOOR_HZ,
        pitch_ceiling=EGG_CEILING_HZ,
        very_accurate=True,
    )
    track = Track(pitch.xs(), np.nan_to_num(pitch.selected_array["frequency"], nan=0.0))
    return sample_track(track, np.asarray(times_s, dtype=float))


def egg_reference_f0(
    samples: np.ndarray,
    sample_rate: float,
    times_s: np.ndarray,
    tolerance_cents: float = DEFAULT_AGREEMENT_CENTS,
) -> np.ndarray:
    """Return EGG reference F0 at ``times_s``: agreed Hz, 0 for both unvoiced, NaN ambiguous.

    The dEGG polarity whose cycle F0 agrees with Praat on more frames is used, since
    laryngograph wiring differs between corpora.
    """
    praat = praat_egg_f0(samples, sample_rate, times_s)
    candidates = [
        agreement_labels(
            cycle_f0(closure_instants(samples, sample_rate, polarity=polarity), times_s),
            praat,
            tolerance_cents,
        )
        for polarity in (1, -1)
    ]
    return max(candidates, key=lambda labels: int((labels > 0).sum()))
