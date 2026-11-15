"""The reference pitch estimator's decisions, their tolerances and their ties.

``trace_estimate_f0`` re-derives ``realtime/pitch.py`` ``estimate_f0`` step by step from
the reference's own autocorrelation, in the reference's operation order, and returns its
own result; the parity test asserts that result equals the reference's before trusting
the trace. For each decision it records two sets: ``ties``, every decision with a strict
comparison whose operands lie within the tolerance of each other or of the threshold, and
``unsettled``, the tied decisions whose other verdict could change the result. The bounds
are derived in ``test_pitch_parity.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from tests.test_rust_core.fft_bound import UNIT_ROUNDOFF, fft_difference_bound, gamma
from vocal_analyzer.realtime import pitch
from vocal_analyzer.realtime.pitch import PitchEstimate

# Two NumPy windows differ by at most 2**-51 per weight (test_numeric_parity.py); with
# the product's rounding on each side a windowed sample differs by < 2**-50 * |sample|.
WINDOWED_SAMPLE = 2.0**-50
# Python's round(f0, 2) and NumPy-free scalar steps round within a few units of u.
SCALAR_SLACK = 8 * UNIT_ROUNDOFF

# Decisions whose other verdict changes the chosen lag, and so every field but the
# window length.
LAG_DECISIONS = (
    "energy",
    "peak set",
    "argmax",
    "shorter-lag rejection",
    "prior peak set",
    "prior argmax",
    "prior confidence",
    "prior preference",
)
# Decisions whose other verdict changes voicing and the published F0 but not the lag.
VOICING_DECISIONS = ("confidence threshold", "parabolic denominator", "pitch range")


@dataclass
class EstimateTrace:
    result: PitchEstimate
    ties: set[str] = field(default_factory=set)
    unsettled: set[str] = field(default_factory=set)
    # Bound on |Rust - reference| for every normalized autocorrelation value.
    tolerance: float = 0.0
    # The unrounded F0 and the bound on its difference, when the reference reached it.
    f0: float | None = None
    f0_tolerance: float = 0.0
    level_gate_margin: float = math.inf

    def tie(self, decision: str, *, unsettled: bool = False) -> None:
        self.ties.add(decision)
        if unsettled:
            self.unsettled.add(decision)


def autocorrelation_lag_error(mono: np.ndarray, windowed: np.ndarray, fft_size: int) -> float:
    """Bound on any autocorrelation lag's difference, as the test derives it."""
    window_norm = float(np.linalg.norm(windowed))
    spectrum_norm = math.sqrt(fft_size) * window_norm
    spectrum_error = math.sqrt(2) * fft_difference_bound(fft_size, spectrum_norm) + math.sqrt(
        fft_size
    ) * WINDOWED_SAMPLE * float(np.linalg.norm(mono))
    power_error = (
        2 * spectrum_norm * spectrum_error
        + spectrum_error**2
        + 6 * UNIT_ROUNDOFF * spectrum_norm**2
    ) / fft_size
    power = np.square(np.abs(np.fft.rfft(windowed, n=fft_size)))
    full_power_norm = math.sqrt(
        max(0.0, 2 * float(np.sum(power**2)) - power[0] ** 2 - power[-1] ** 2)
    )
    inverse = fft_difference_bound(fft_size, full_power_norm / math.sqrt(fft_size), inverse=True)
    return power_error + inverse


def _peaks(
    values: np.ndarray, lo: int, hi: int, tolerance: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, bool]:
    """Lags in lo..hi that are local maxima in the reference, surely, and possibly, and
    whether any of the ``>=`` comparisons behind them is tied."""
    segment = values[lo : hi + 1]
    left, right = segment - values[lo - 1 : hi], segment - values[lo + 1 : hi + 2]
    margin = 2 * tolerance
    reference = lo + np.flatnonzero((left >= 0) & (right >= 0))
    sure = lo + np.flatnonzero((left > margin) & (right > margin))
    possible = lo + np.flatnonzero((left >= -margin) & (right >= -margin))
    tied = bool(np.any(np.abs(left) <= margin) or np.any(np.abs(right) <= margin))
    return reference, sure, possible, tied


def _choose(
    values: np.ndarray, lo: int, hi: int, tolerance: float, trace: EstimateTrace, prefix: str
) -> int | None:
    """The first-maximum local peak in lo..hi, recording peak and argmax ties."""
    reference, sure, possible, tied = _peaks(values, lo, hi, tolerance)
    if tied:
        trace.tie(f"{prefix}peak set")
    if len(reference) == 0:
        if len(possible):
            trace.tie(f"{prefix}peak set", unsettled=True)
        return None
    # np.argmax: the first of the largest, each candidate against the best so far.
    choice = int(reference[0])
    for candidate in reference[1:]:
        if abs(values[candidate] - values[choice]) <= 2 * tolerance:
            trace.tie(f"{prefix}argmax")
        if values[candidate] > values[choice]:
            choice = int(candidate)
    if choice not in sure:
        trace.tie(f"{prefix}peak set", unsettled=True)
    rivals = [int(lag) for lag in possible if lag != choice]
    close = [lag for lag in rivals if values[lag] >= values[choice] - 2 * tolerance]
    if any(lag not in sure for lag in close):
        trace.tie(f"{prefix}peak set", unsettled=True)
    if any(lag in sure for lag in close):
        trace.tie(f"{prefix}argmax", unsettled=True)
    return choice


def _shorter_rejects(
    values: np.ndarray, lag: int, min_lag: int, tolerance: float, trace: EstimateTrace
) -> bool:
    """``max(shorter peaks) > max(0.8, n[lag])``."""
    reference, sure, possible, tied = _peaks(values, 1, min_lag - 1, tolerance)
    if tied:
        trace.tie("shorter peak set")
    margin = 2 * tolerance
    at_lag = float(values[lag])
    if len(reference) and abs(at_lag - 0.8) <= tolerance:
        trace.tie("shorter-lag rejection")
    threshold = max(0.8, at_lag)
    if any(values[lag] >= threshold - margin for lag in possible) and not any(
        values[lag] > threshold + margin for lag in sure
    ):
        trace.tie("shorter-lag rejection", unsettled=True)
    return bool(len(reference)) and float(np.max(values[reference])) > threshold


def _prefer_prior(
    values: np.ndarray,
    lag: int,
    prior_lag: float,
    bounds: tuple[int, int],
    min_confidence: float,
    tolerance: float,
    trace: EstimateTrace,
) -> int:
    lo = max(bounds[0], int(np.floor(prior_lag * (1.0 - pitch.CONTINUITY_LAG_WINDOW))))
    hi = min(bounds[1], int(np.ceil(prior_lag * (1.0 + pitch.CONTINUITY_LAG_WINDOW))))
    if lo > hi or lo <= lag <= hi:
        return lag
    choice = _choose(values, lo, hi, tolerance, trace, "prior ")
    if choice is None:
        return lag
    value = float(values[choice])
    if abs(value - min_confidence) <= tolerance:
        trace.tie("prior confidence", unsettled=True)
    if value < min_confidence:
        return lag
    preference = pitch.CONTINUITY_PREFERENCE * float(values[lag])
    if abs(value - preference) <= 2 * tolerance:
        trace.tie("prior preference", unsettled=True)
    return choice if value >= preference else lag


def trace_estimate_f0(
    samples: np.ndarray,
    *,
    sample_rate_hz: int,
    pitch_floor_hz: float = 75.0,
    pitch_ceiling_hz: float = 600.0,
    min_confidence: float = 0.30,
    min_rms: float = 1e-4,
    previous_f0_hz: float | None = None,
) -> EstimateTrace:
    mono = np.asarray(samples, dtype=np.float64)
    duration = len(mono) / sample_rate_hz

    def unvoiced(trace: EstimateTrace, confidence: float = 0.0, override: bool = False):
        trace.result = PitchEstimate(None, confidence, False, duration, prior_override=override)
        return trace

    trace = EstimateTrace(PitchEstimate(None, 0.0, False, duration))
    if len(mono) < 3:
        return trace
    mono = mono - float(np.mean(mono))
    rms = float(np.sqrt(np.mean(np.square(mono))))
    trace.level_gate_margin = abs(rms - min_rms) / min_rms if min_rms > 0 else math.inf
    if rms <= min_rms:
        return trace
    min_lag = max(1, int(np.floor(sample_rate_hz / pitch_ceiling_hz)))
    max_lag = min(len(mono) - 2, int(np.ceil(sample_rate_hz / pitch_floor_hz)))
    if max_lag <= min_lag:
        return trace
    windowed = mono * np.hanning(len(mono))
    fft_size = 1 << ((2 * len(mono) - 1).bit_length())
    autocorr = pitch._autocorrelate_nonnegative(windowed)
    energy = float(autocorr[0])
    lag_error = autocorrelation_lag_error(mono, windowed, fft_size)
    if energy <= lag_error:
        # Either side's energy may be the other's early return, and no bound on n_j holds.
        trace.tie("energy", unsettled=True)
        trace.tolerance = math.inf
    else:
        trace.tolerance = 2 * lag_error / (energy - lag_error) + 2 * UNIT_ROUNDOFF
    if energy <= 0 or not math.isfinite(energy):
        return trace
    normalized = autocorr / autocorr[0]
    tolerance = trace.tolerance

    lag = _choose(normalized, min_lag, max_lag, tolerance, trace, "")
    if lag is None:
        return trace
    if _shorter_rejects(normalized, lag, min_lag, tolerance, trace):
        return trace
    override = False
    if previous_f0_hz is not None and math.isfinite(previous_f0_hz) and previous_f0_hz > 0:
        preferred = _prefer_prior(
            normalized,
            lag,
            sample_rate_hz / previous_f0_hz,
            (min_lag, max_lag),
            min_confidence,
            tolerance,
            trace,
        )
        override, lag = preferred != lag, preferred
    value = float(normalized[lag])
    if abs(value - 1.0) <= tolerance or abs(value) <= tolerance:
        trace.tie("confidence clamp")
    confidence = pitch._clamp_confidence(value)
    before, at, after = normalized[lag - 1], normalized[lag], normalized[lag + 1]
    denominator = float(before - (2.0 * at) + after)
    if abs(abs(denominator) - 1e-12) <= 4 * tolerance:
        trace.tie("parabolic denominator", unsettled=True)
    lag_estimate = float(lag)
    offset = 0.0
    if abs(denominator) > 1e-12:
        offset = float(0.5 * (before - after) / denominator)
        lag_estimate += offset
    # A clamped confidence is never below 0, so a zero threshold cannot flip.
    if min_confidence > 0 and abs(confidence - min_confidence) <= tolerance:
        trace.tie("confidence threshold", unsettled=True)
    if confidence < min_confidence:
        return unvoiced(trace, confidence, override)

    f0 = trace.f0 = sample_rate_hz / lag_estimate
    spread = abs(denominator) - 4 * tolerance
    offset_error = (tolerance + 4 * tolerance * abs(offset)) / spread if spread > 0 else math.inf
    trace.f0_tolerance = abs(f0) * (offset_error + SCALAR_SLACK * lag) / abs(lag_estimate)
    trace.f0_tolerance += SCALAR_SLACK * abs(f0)
    if min(abs(f0 - pitch_floor_hz), abs(f0 - pitch_ceiling_hz)) <= trace.f0_tolerance:
        trace.tie("pitch range", unsettled=True)
    if not pitch_floor_hz <= f0 <= pitch_ceiling_hz:
        return unvoiced(trace, confidence, override)
    boundary = (math.floor(f0 * 100.0) + 0.5) / 100.0
    if abs(f0 - boundary) <= trace.f0_tolerance + SCALAR_SLACK * f0:
        trace.tie("rounding", unsettled=True)
    trace.result = PitchEstimate(
        round(float(f0), 2), confidence, True, duration, prior_override=override
    )
    return trace


@dataclass(frozen=True)
class PeriodicityTrace:
    value: float
    tolerance: float
    threshold_tie: bool


def trace_frame_periodicity(
    frame: np.ndarray, *, sample_rate_hz: int, f0_hz: float
) -> PeriodicityTrace:
    """The reference value, and the bound on two dot-product orders (Higham's gamma_n)."""
    value = pitch.frame_periodicity_at(frame, sample_rate_hz=sample_rate_hz, f0_hz=f0_hz)
    samples = np.asarray(frame, dtype=np.float64)
    lag = round(sample_rate_hz / f0_hz)
    if lag <= 0 or lag >= len(samples):
        return PeriodicityTrace(value, 0.0, False)
    head, tail = samples[:-lag], samples[lag:]
    norm_product = math.sqrt(float(np.sum(head * head)) * float(np.sum(tail * tail)))
    if norm_product <= 0.0:
        return PeriodicityTrace(value, 0.0, False)
    g = gamma(len(head))
    cross = float(np.sum(np.abs(head * tail)))
    tolerance = (2 * g * cross / norm_product + abs(value) * (2 * g + 2 * UNIT_ROUNDOFF)) * (
        1 + 1e-6
    ) + 2 * UNIT_ROUNDOFF * abs(value)
    threshold = pitch.FRAME_PERIODICITY_VOICED_THRESHOLD
    return PeriodicityTrace(value, tolerance, abs(value - threshold) <= tolerance)


@dataclass(frozen=True)
class LowerOctaveTrace:
    # The trace's own verdict, and the reference's, which the test asserts it equals.
    result: bool
    reference: bool
    ties: frozenset[str]
    # Whether a tied comparison's other verdict could change the result.
    unsettled: bool


def _possible(outcome: bool, tied: bool) -> set[bool]:
    return {outcome, not outcome} if tied else {outcome}


def trace_lower_octave_support(
    samples: np.ndarray, *, sample_rate_hz: int, lower_f0_hz: float
) -> LowerOctaveTrace:
    """The verdict re-derived in the reference's order, and the comparisons a rounding
    difference can flip."""
    reference = pitch.has_lower_octave_spectral_support(
        samples, sample_rate_hz=sample_rate_hz, lower_f0_hz=lower_f0_hz
    )
    mono = np.asarray(samples, dtype=np.float64)
    if len(mono) < 3:
        return LowerOctaveTrace(False, reference, frozenset(), False)
    centered = mono - float(np.mean(mono))
    windowed = centered * np.hanning(len(centered))
    n = len(centered)
    power = np.square(np.abs(np.fft.rfft(windowed)))
    error = fft_difference_bound(n, math.sqrt(n) * float(np.linalg.norm(windowed)))
    error += math.sqrt(n) * WINDOWED_SAMPLE * float(np.linalg.norm(centered))
    bin_error = 2 * np.sqrt(power) * error + error**2 + 6 * UNIT_ROUNDOFF * power
    ties: set[str] = set()
    # Each tie that can only turn the verdict to False.
    to_false = False
    if not np.any(power[1:] > bin_error[1:]) and np.any(power[1:] > 0):
        # An all-zero spectrum is exact on both sides; any other is within rounding of it.
        ties.add("spectrum empty")
        to_false = True
    if not np.any(power[1:] > 0):
        return LowerOctaveTrace(False, reference, frozenset(ties), False)
    frequencies = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    bin_width_hz = sample_rate_hz / n
    half_width = max(1.5 * bin_width_hz, 0.04 * lower_f0_hz)
    noise_power = float(np.median(power[1:]))
    bands = [
        np.abs(frequencies - harmonic * lower_f0_hz) <= half_width
        for harmonic in range(1, pitch.LOWER_OCTAVE_MAX_HARMONIC + 1)
    ]
    powers = [float(np.sum(power[band])) for band in bands]
    errors = [
        2 * math.sqrt(value) * error
        + error**2
        + (6 * UNIT_ROUNDOFF + 2 * gamma(int(np.count_nonzero(band)))) * value
        for value, band in zip(powers, bands, strict=True)
    ]
    total, total_error = sum(powers), sum(errors) + 2 * gamma(8) * sum(powers)
    if total <= total_error:
        ties.add("total power")
        to_false = True
    if total <= 0:
        return LowerOctaveTrace(False, reference, frozenset(ties), False)
    odd = sum(powers[index] for index in range(0, pitch.LOWER_OCTAVE_MAX_HARMONIC, 2))
    fraction = odd / total
    bins = int(np.count_nonzero(np.abs(frequencies - lower_f0_hz) <= half_width))
    prominence = powers[0] / max(np.finfo(np.float64).tiny, noise_power * bins)
    result = (
        fraction >= pitch.LOWER_OCTAVE_MIN_ODD_POWER_FRACTION
        and prominence >= pitch.LOWER_OCTAVE_MIN_FUNDAMENTAL_PROMINENCE
    )

    odd_error = sum(errors[0::2]) + 2 * gamma(4) * odd
    low = (odd - odd_error) / (total + total_error)
    high = (odd + odd_error) / (total - total_error) if total > total_error else math.inf
    fraction_tie = (
        low * (1 - SCALAR_SLACK)
        <= pitch.LOWER_OCTAVE_MIN_ODD_POWER_FRACTION
        <= high * (1 + SCALAR_SLACK)
    )
    tiny = np.finfo(np.float64).tiny
    noise_low = float(np.median(power[1:] - bin_error[1:])) * bins
    noise_high = float(np.median(power[1:] + bin_error[1:])) * bins
    prominence_low = (powers[0] - errors[0]) / max(tiny, noise_high)
    prominence_high = (powers[0] + errors[0]) / max(tiny, noise_low)
    threshold = pitch.LOWER_OCTAVE_MIN_FUNDAMENTAL_PROMINENCE
    prominence_tie = (
        prominence_low * (1 - SCALAR_SLACK) <= threshold <= prominence_high * (1 + SCALAR_SLACK)
    )
    outcomes = {
        a and b
        for a in _possible(fraction >= pitch.LOWER_OCTAVE_MIN_ODD_POWER_FRACTION, fraction_tie)
        for b in _possible(prominence >= threshold, prominence_tie)
    }
    if to_false:
        outcomes.add(False)
    if fraction_tie:
        ties.add("odd fraction")
    if prominence_tie:
        ties.add("prominence")
    return LowerOctaveTrace(result, reference, frozenset(ties), len(outcomes) == 2)
