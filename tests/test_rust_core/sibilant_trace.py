"""The reference sibilant frame decisions, their tolerances and their ties.

``trace_view`` follows ``engine/sibilants.py`` ``build_sibilant_frame_view`` on the
reference's own frame and bounds every value the view carries; ``trace_decision``
follows ``decide_sibilant_candidate_frame`` and records, per threshold, whether a
difference within the tolerance could flip it, and whether that could flip the verdict.
The bounds are derived in ``test_sibilants_parity.py``.
"""

from __future__ import annotations

import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from itertools import product

import numpy as np

from tests.test_rust_core.fft_bound import UNIT_ROUNDOFF, fft_difference_bound, gamma
from tests.test_rust_core.pitch_trace import WINDOWED_SAMPLE
from vocal_analyzer.engine import sibilants as engine
from vocal_analyzer.engine.sibilants import SibilantCandidateFrame, SibilantFrameSpectralView

# Each of libm's and the platform's log, log10 and pow is within one ulp of the true
# value, so the two differ by two ulps.
TWO_ULPS = 2 * 2 * UNIT_ROUNDOFF
SECOND_ORDER = 1 + 1e-6
# The largest x whose exp(x) is finite.
MAX_EXPONENT = math.log(sys.float_info.max)
# Candidate fields and the decisions they feed.
MOMENTS = ("center_of_gravity_hz", "spread_hz", "skewness", "kurtosis")


@dataclass
class ViewTrace:
    view: SibilantFrameSpectralView | None
    # The spectrum's per-bin power bound, and the bounds on the two band powers.
    bin_error: np.ndarray | None = None
    high_tolerance: float = 0.0
    total_tolerance: float = 0.0
    tied: bool = False


@dataclass
class DecisionTrace:
    candidate: SibilantCandidateFrame | None
    tolerances: dict[str, float] = field(default_factory=dict)
    # Thresholds a difference within tolerance could cross, and whether the verdict could
    # change with them.
    ties: set[str] = field(default_factory=set)
    verdict_tie: bool = False
    # Moment-band bins within their bound of zero: each is a tied ``bin <= 0`` in
    # ``_band_flatness``.
    zero_bin_ties: int = 0


def _band_bound(mask: np.ndarray, power: np.ndarray, bin_error: np.ndarray) -> float:
    return float(np.sum(bin_error[mask])) + 2 * gamma(int(np.count_nonzero(mask))) * float(
        np.sum(power[mask])
    )


def trace_view(frame: np.ndarray, rate: float, start_time_s: float) -> ViewTrace:
    view = engine.build_sibilant_frame_view(frame, rate, start_time_s=start_time_s)
    spectrum = engine.sibilant_frame_frequency_view(frame, rate)
    if spectrum is None:
        # Every bin is exactly zero on both sides, or a bin is not finite.
        return ViewTrace(view)
    freqs, power = spectrum
    n = len(frame)
    windowed = frame * np.hamming(n)
    error = fft_difference_bound(n, math.sqrt(n) * float(np.linalg.norm(windowed)))
    error += math.sqrt(n) * WINDOWED_SAMPLE * float(np.linalg.norm(frame))
    bin_error = 2 * np.sqrt(power) * error + error**2 + 6 * UNIT_ROUNDOFF * power
    nyquist = rate / 2.0
    high_mask = (freqs >= engine.HIGH_BAND_LOW_HZ) & (
        freqs <= min(engine.HIGH_BAND_HIGH_HZ, nyquist)
    )
    total_mask = (freqs >= 0.0) & (freqs <= nyquist)
    trace = ViewTrace(
        view,
        bin_error,
        _band_bound(high_mask, power, bin_error),
        _band_bound(total_mask, power, bin_error),
    )
    high, total = float(np.sum(power[high_mask])), float(np.sum(power[total_mask]))
    trace.tied = high <= trace.high_tolerance or total <= trace.total_tolerance
    return trace


def _moment_bounds(
    freqs: np.ndarray, power: np.ndarray, bin_error: np.ndarray
) -> dict[str, float] | None:
    mask = (freqs >= engine.MOMENT_BAND_LOW_HZ) & (freqs <= engine.MOMENT_BAND_HIGH_HZ)
    f, p, e = freqs[mask], power[mask], bin_error[mask]
    moments = engine.sibilant_spectral_moments(
        freqs, power, engine.MOMENT_BAND_LOW_HZ, engine.MOMENT_BAND_HIGH_HZ
    )
    if moments is None:
        return None
    cog, spread, skewness, kurtosis = moments
    g = 2 * gamma(len(p))
    total = float(np.sum(p))
    total_error = float(np.sum(e)) + g * total
    floor = total - total_error
    if floor <= 0:
        # Every moment divides by T, which the bound does not keep from zero.
        return {name: math.inf for name in (*MOMENTS, "flatness", "existence")}
    centered = f - cog
    z = centered / spread
    first = float(np.sum(centered * p)) / total
    variance = spread**2
    d_cog = (
        float(np.sum(np.abs(centered) * e)) + g * (float(np.sum(f * p)) + cog * total)
    ) / floor + 2 * UNIT_ROUNDOFF * cog
    d_variance = (
        (float(np.sum(np.abs(centered**2 - variance) * e)) + 2 * g * variance * total) / floor
        + d_cog * (2 * abs(first) + d_cog)
        + 6 * UNIT_ROUNDOFF * variance
    )
    d_spread = d_variance / (spread + math.sqrt(max(variance - d_variance, 0.0)))
    d_spread += UNIT_ROUNDOFF * spread
    abs_third = float(np.sum(np.abs(z) ** 3 * p)) / total
    second = float(np.sum(z**2 * p)) / total
    d_skewness = (
        float(np.sum(np.abs(z**3 - skewness) * e)) / floor
        + 3 * second * d_cog / spread
        + 3 * abs(skewness) * d_spread / spread
        + (2 * g + 2 * TWO_ULPS + 8 * UNIT_ROUNDOFF) * abs_third
    )
    d_kurtosis = (
        float(np.sum(np.abs(z**4 - kurtosis) * e)) / floor
        + 4 * abs_third * d_cog / spread
        + 4 * kurtosis * d_spread / spread
        + (2 * g + 2 * TWO_ULPS + 10 * UNIT_ROUNDOFF) * kurtosis
    )

    d_flatness = math.inf
    # ``_band_flatness`` returns 0 when a bin is <= 0. A bin within its bound of zero
    # leaves that comparison, and so the flatness, undetermined, and log P_k has no bound
    # there.
    if np.all(p > e):
        log_error = e / (p - e) + TWO_ULPS * np.abs(np.log(p))
        mean_log = float(np.mean(np.log(p)))
        d_mean_log = float(np.mean(log_error)) + g * float(np.mean(np.abs(np.log(p))))
        # A bin just above its bound gives log P_k a bound past the float range of exp;
        # the flatness bound is then infinite, and the decision a tie.
        if d_mean_log + UNIT_ROUNDOFF <= MAX_EXPONENT:
            numerator = math.expm1(d_mean_log + UNIT_ROUNDOFF) + TWO_ULPS
            mean_power = total / len(p)
            mean_error = float(np.mean(e)) + g * mean_power
            denominator = (
                mean_error / (mean_power - mean_error) if mean_power > mean_error else math.inf
            )
            flatness = math.exp(mean_log) / mean_power
            d_flatness = flatness * (
                numerator + denominator + numerator * denominator + 2 * UNIT_ROUNDOFF
            )
    bounds = dict(
        zip(MOMENTS, (d_cog, d_spread, d_skewness, d_kurtosis), strict=True),
        flatness=d_flatness,
        # Whether a moment can become undefined: T or the variance within its bound of 0.
        existence=0.0 if variance > d_variance else math.inf,
    )
    assert not any(math.isnan(value) for value in bounds.values()), bounds
    return {name: SECOND_ORDER * value for name, value in bounds.items()}


def _possible(outcome: bool, tied: bool) -> set[bool]:
    return {outcome, not outcome} if tied else {outcome}


def _quotient_bound(error: float, value: float, value_error: float) -> float:
    """``error / (value - value_error)``, unbounded where the premise ``value > error`` fails."""
    return error / (value - value_error) if value > value_error else math.inf


def trace_decision(
    trace: ViewTrace, peak_high_power: float, peak_tolerance: float
) -> DecisionTrace:
    """``decide_sibilant_candidate_frame`` in the reference's order, with its ties.

    The verdict is derived from the trace's values and asserted equal to the reference's.
    Every threshold is checked for a tie, including ones the reference's early returns
    skip, so the tie counts are an upper bound on the comparisons the two sides evaluate.
    """
    view = trace.view
    assert view is not None and trace.bin_error is not None
    reference = engine.decide_sibilant_candidate_frame(
        view, peak_high_power=peak_high_power, voiced_times=np.array([])
    )
    result = DecisionTrace(None)
    result.ties = set()
    if peak_high_power <= peak_tolerance:
        result.ties.add("peak sign")
    if peak_high_power <= 0:
        result.verdict_tie = "peak sign" in result.ties
        assert reference is None
        return result
    high, total = view.high_power, view.total_power
    high_ratio = high / total
    high_db_relative = 10.0 * np.log10(high / peak_high_power)
    moments = engine.sibilant_spectral_moments(
        view.freqs, view.power, engine.MOMENT_BAND_LOW_HZ, engine.MOMENT_BAND_HIGH_HZ
    )
    bounds = _moment_bounds(view.freqs, view.power, trace.bin_error)
    if moments is None or bounds is None:
        # A view has high-band power inside the moment band, so this needs T or the
        # variance at zero: count it as undetermined.
        result.ties.add("moments")
        result.verdict_tie = True
        assert reference is None
        return result
    band = (view.freqs >= engine.MOMENT_BAND_LOW_HZ) & (view.freqs <= engine.MOMENT_BAND_HIGH_HZ)
    result.zero_bin_ties = int(np.count_nonzero(view.power[band] <= trace.bin_error[band]))
    d_high, d_total = trace.high_tolerance, trace.total_tolerance
    d_ratio = (d_high + high_ratio * d_total) * _quotient_bound(1.0, total, d_total)
    d_ratio += 2 * UNIT_ROUNDOFF * high_ratio
    relative = _quotient_bound(d_high, high, d_high) + _quotient_bound(
        peak_tolerance, peak_high_power, peak_tolerance
    )
    db = float(high_db_relative)
    d_db = (10.0 / math.log(10.0)) * relative * (1 + relative) + 2 * TWO_ULPS * abs(db)
    d_db += 4 * UNIT_ROUNDOFF * abs(db) + 10.0 * TWO_ULPS
    result.tolerances = {
        **{name: bounds[name] for name in MOMENTS},
        "high_band_ratio": SECOND_ORDER * d_ratio,
        "high_band_db_relative": SECOND_ORDER * d_db,
        "zero_crossing_rate": 0.0,
    }
    flatness = engine._band_flatness(view.freqs, view.power)
    level_tolerance = result.tolerances["high_band_db_relative"]
    checks = {
        "moments": (True, bounds["existence"] > 0),
        "high band ratio": (
            not high_ratio < engine.MIN_HIGH_BAND_RATIO,
            abs(high_ratio - engine.MIN_HIGH_BAND_RATIO) <= result.tolerances["high_band_ratio"],
        ),
        "flatness": (
            not flatness > engine.MAX_MOMENT_BAND_FLATNESS,
            abs(flatness - engine.MAX_MOMENT_BAND_FLATNESS) <= bounds["flatness"],
        ),
        "relative level": (
            not high_db_relative < engine.MIN_RELATIVE_HIGH_BAND_DB,
            abs(db - engine.MIN_RELATIVE_HIGH_BAND_DB) <= level_tolerance,
        ),
        # Zero crossings are counted the same way on both sides: exact.
        "zero crossings": (
            not view.zero_crossing_rate < engine.MIN_ZERO_CROSSING_RATE,
            view.zero_crossing_rate == engine.MIN_ZERO_CROSSING_RATE,
        ),
    }
    result.ties |= {name for name, (_, tied) in checks.items() if tied}
    passed = all(passed for passed, _ in checks.values())
    if passed:
        cog, spread, skewness, kurtosis = moments
        result.candidate = SibilantCandidateFrame(
            start_time=view.start_time,
            end_time=view.end_time,
            center_time=view.center_time,
            center_of_gravity_hz=cog,
            spread_hz=spread,
            skewness=skewness,
            kurtosis=kurtosis,
            high_band_ratio=high_ratio,
            high_band_db_relative=db,
            zero_crossing_rate=view.zero_crossing_rate,
        )
    assert result.candidate == reference, (result.candidate, reference)
    outcomes = {
        all(combination)
        for combination in product(*(_possible(passed, tied) for passed, tied in checks.values()))
    }
    result.verdict_tie = len(outcomes) == 2
    return result


@dataclass
class SegmentTrace:
    segments: list[engine.SibilantSegment]
    # Per segment rule, the comparisons evaluated and the ties among them.
    evaluated: Counter[str] = field(default_factory=Counter)
    ties: Counter[str] = field(default_factory=Counter)


def trace_segments(frames: list[tuple[SibilantCandidateFrame, float]]) -> SegmentTrace:
    """``form_sibilant_segments`` in the reference's order on (candidate, cog bound) pairs.

    Frame times are exact on both sides, so the gap and duration rules tie only at
    equality with the threshold; the median of a group's centres moves by at most the
    largest bound in the group.
    """
    trace = SegmentTrace([])
    ordered = sorted(frames, key=lambda pair: pair[0].start_time)
    groups: list[list[tuple[SibilantCandidateFrame, float]]] = []
    for pair in ordered:
        if groups:
            gap = pair[0].start_time - groups[-1][-1][0].end_time
            threshold = engine.MAX_SEGMENT_GAP_S + 1e-9
            trace.evaluated["gap"] += 1
            trace.ties["gap"] += gap == threshold
            if gap <= threshold:
                groups[-1].append(pair)
                continue
        groups.append([pair])
    for group in groups:
        candidates = tuple(frame for frame, _ in group)
        start_time, end_time = candidates[0].start_time, candidates[-1].end_time
        duration = end_time - start_time
        trace.evaluated["duration"] += 1
        trace.ties["duration"] += duration == engine.MIN_SEGMENT_DURATION_S
        if duration < engine.MIN_SEGMENT_DURATION_S:
            continue
        median_cog = float(np.median([frame.center_of_gravity_hz for frame in candidates]))
        trace.evaluated["median cog"] += 1
        bound = max(cog_bound for _, cog_bound in group)
        trace.ties["median cog"] += abs(median_cog - engine.MIN_SIBILANT_COG_HZ) <= bound
        if median_cog < engine.MIN_SIBILANT_COG_HZ:
            continue
        trace.segments.append(
            engine.SibilantSegment(start_time=start_time, end_time=end_time, frames=candidates)
        )
    assert trace.segments == engine.form_sibilant_segments([frame for frame, _ in frames])
    return trace
