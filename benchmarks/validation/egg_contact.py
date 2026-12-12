"""Native-rate hybrid EGG contact quotient with an independent 35% crossing check."""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from scipy.signal import butter, sosfiltfilt

from benchmarks.validation.egg_f0 import (
    EGG_CEILING_HZ,
    EGG_FLOOR_HZ,
    PRAAT_TIME_STEP_S,
    _degg_closures,
    praat_egg_f0,
)
from benchmarks.validation.reference_tracks import agreement_labels

HYBRID_THRESHOLD = 3 / 7
SECONDARY_THRESHOLD = 0.35
POLARITY_FLANK_RATIO = 2.0
_BLOCK_S = 0.020
# Very accurate Praat autocorrelation uses a six-period window at the pitch floor.
_PITCH_MARGIN_S = 3 / EGG_FLOOR_HZ + PRAAT_TIME_STEP_S
MIN_PITCH_DURATION_S = 2 * _PITCH_MARGIN_S


def analysis_blocks(filtered_egg: np.ndarray, rate: int) -> tuple[np.ndarray, np.ndarray]:
    """Return full 20 ms blocks with room for Praat's window, and their centers."""
    width = round(_BLOCK_S * rate)
    count = filtered_egg.size // width
    centers_s = (np.arange(count) + 0.5) * width / rate
    interior = (centers_s >= _PITCH_MARGIN_S) & (
        centers_s <= filtered_egg.size / rate - _PITCH_MARGIN_S
    )
    return filtered_egg[: count * width].reshape(count, width)[interior], centers_s[interior]


def noise_floor(blocks: np.ndarray, voiced: np.ndarray) -> float:
    """Use twice the unvoiced 20th-percentile range, capped at 10% of voiced median range.

    With either group absent there is no evidence for a floor.
    """
    if not np.any(voiced) or np.all(voiced):
        return 0.0
    ranges = np.ptp(blocks, axis=1)
    return float(min(2 * np.percentile(ranges[~voiced], 20), 0.1 * np.median(ranges[voiced])))


def validity_mask(
    periods_s: np.ndarray,
    praat_hz: np.ndarray,
    peak_to_peak: np.ndarray,
    floor: float,
    cq_hybrid: np.ndarray,
    cq_35: np.ndarray,
) -> np.ndarray:
    """Require in-range cycle F0, midpoint Praat agreement, amplitude and both CQs."""
    in_range = (periods_s >= 1 / EGG_CEILING_HZ) & (periods_s <= 1 / EGG_FLOOR_HZ)
    f0 = np.divide(1.0, periods_s, out=np.zeros_like(periods_s), where=in_range)
    agreed = agreement_labels(f0, praat_hz) > 0
    return (
        in_range
        & agreed
        & (peak_to_peak > floor)
        & (cq_hybrid > 0)
        & (cq_hybrid < 1)
        & (cq_35 > 0)
        & (cq_35 < 1)
    )


def _polarity(blocks: np.ndarray) -> int:
    """Only orient files with at least a twofold derivative asymmetry."""
    if not len(blocks):
        return 0
    degg = np.diff(blocks, axis=1)
    positive = np.median(np.maximum(np.max(degg, axis=1), 0))
    negative = np.median(np.maximum(-np.min(degg, axis=1), 0))
    if positive > 0 and positive >= POLARITY_FLANK_RATIO * negative:
        return 1
    if negative > 0 and negative >= POLARITY_FLANK_RATIO * positive:
        return -1
    return 0


_CLOSURE_SMOOTHING_S = 0.00012
_CLOSURE_SEARCH_S = 0.00025


def _quadratic_peak(values: np.ndarray, index: int) -> float:
    """Return the sub-sample index of an interior local extremum."""
    left, center, right = values[index - 1 : index + 2]
    curvature = left - 2 * center + right
    offset = (left - right) / (2 * curvature) if curvature else 0.0
    return float(index + offset)


def _closures(signal: np.ndarray, degg: np.ndarray, rate: int) -> np.ndarray:
    """Use a smoothed derivative to select peaks, then measure on the original dEGG."""
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks

    # Smoothing commutes with the first difference used by the EGG F0 peak selector.
    guide = gaussian_filter1d(signal, _CLOSURE_SMOOTHING_S * rate)
    seed_samples = _degg_closures(guide, rate, 1) * rate
    peaks = find_peaks(degg, height=0)[0]
    peak_samples = peaks + 0.5
    radius = _CLOSURE_SEARCH_S * rate
    starts = np.searchsorted(peak_samples, seed_samples - radius)
    stops = np.searchsorted(peak_samples, seed_samples + radius, side="right")
    closures = []
    for start, stop in zip(starts, stops, strict=True):
        candidates = peaks[start:stop]
        if candidates.size:
            index = int(candidates[np.argmax(degg[candidates])])
            sample = _quadratic_peak(degg, index)
            closures.append(sample + 0.5)
    return np.asarray(closures, dtype=float)


def _linear_sample(signal: np.ndarray, sample: float) -> float:
    index = int(sample)
    fraction = sample - index
    return float(signal[index] + fraction * (signal[index + 1] - signal[index]))


def _crossing(points: np.ndarray, values: np.ndarray, level: float, *, rising: bool) -> float:
    high = values >= level
    if rising:
        edges = np.flatnonzero(~high[:-1] & high[1:])
    else:
        edges = np.flatnonzero(high[:-1] & ~high[1:])
    if not edges.size:
        return math.nan
    index = edges[-1] if rising else edges[0]
    fraction = (level - values[index]) / (values[index + 1] - values[index])
    return float(points[index] + fraction * (points[index + 1] - points[index]))


def _cycle_shape(
    signal: np.ndarray, start: float, stop: float, rise_start: int
) -> tuple[float, float, float]:
    """Return cycle range, hybrid CQ, and CQ at the 35% amplitude threshold."""
    period = stop - start
    first = int(start) + 1
    last = math.ceil(stop)
    points = np.r_[start, np.arange(first, last), stop]
    interior = signal[first:last]
    values = np.r_[_linear_sample(signal, start), interior, _linear_sample(signal, stop)]
    maximum = int(np.argmax(values))
    minimum = float(np.min(values))
    amplitude = float(values[maximum] - minimum)
    hybrid = minimum + HYBRID_THRESHOLD * amplitude
    secondary = minimum + SECONDARY_THRESHOLD * amplitude

    fall_points = points[maximum:]
    fall_values = values[maximum:]
    fall_hybrid = _crossing(fall_points, fall_values, hybrid, rising=False)
    fall_35 = _crossing(fall_points, fall_values, secondary, rising=False)
    # The 35% contact onset can precede the derivative peak that defines the cycle boundary.
    before = np.arange(rise_start, math.ceil(start))
    rise_35 = _crossing(
        np.r_[before, points[: maximum + 1]],
        np.r_[signal[before], values[: maximum + 1]],
        secondary,
        rising=True,
    )
    return amplitude, (fall_hybrid - start) / period, (fall_35 - rise_35) / period


@dataclass(frozen=True)
class ContactTrack:
    times: np.ndarray
    cq: np.ndarray
    f0: np.ndarray
    closures: np.ndarray


def contact_track(egg: np.ndarray, rate: int) -> ContactTrack | None:
    """Return usable 40 ms frames at 10 ms steps on the EGG clock."""
    if rate <= 6000 or egg.ndim != 1 or not np.isfinite(egg).all():
        raise ValueError("Expected finite mono EGG above 6 kHz")
    if len(egg) < MIN_PITCH_DURATION_S * rate:
        return None
    sos = butter(4, [30, min(5000, 0.45 * rate)], "bandpass", fs=rate, output="sos")
    filtered = sosfiltfilt(sos, egg)
    blocks, centers = analysis_blocks(filtered, rate)
    voiced = praat_egg_f0(filtered, rate, centers) > 0
    sign = _polarity(blocks[voiced])
    if sign == 0:
        return None

    signal = filtered * sign
    marks = _closures(signal, np.diff(signal) * rate, rate)
    if marks.size < 2:
        return None
    periods = np.diff(marks) / rate
    shapes = [
        _cycle_shape(signal, a, b, int(marks[i - 1]) if i else max(0, int(2 * a - b)))
        for i, (a, b) in enumerate(pairwise(marks))
    ]
    amplitude, cq, secondary = np.array(shapes).T
    midpoints = marks[:-1] / rate + periods / 2
    valid = validity_mask(
        periods,
        praat_egg_f0(filtered, rate, midpoints),
        amplitude,
        noise_floor(blocks, voiced),
        cq,
        secondary,
    )
    steps = np.arange(1, math.ceil(len(egg) * 100 / rate))
    left = np.searchsorted(midpoints[valid], (steps - 2) / 100)
    right = np.searchsorted(midpoints[valid], (steps + 2) / 100)
    keep = right - left >= 3
    if not keep.any():
        return None
    windows = [slice(a, b) for a, b in zip(left[keep], right[keep], strict=True)]
    contact, f0 = cq[valid], 1 / periods[valid]
    return ContactTrack(
        steps[keep] / 100,
        np.array([contact[w].mean() for w in windows]),
        np.array([np.median(f0[w]) for w in windows]),
        marks[:-1][valid] / rate,
    )
