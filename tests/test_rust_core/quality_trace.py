"""The reference live-quality estimate's decisions, their tolerances and their ties.

``trace_live_quality`` follows ``realtime/quality.py`` ``estimate_live_quality`` on the
reference's own values and records, for each decision and each rounding, whether a
difference within the tolerance could flip it. The bounds are derived in
``test_quality_parity.py``; the parity test checks that the trace reaches the
reference's result before trusting it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from tests.test_rust_core.fft_bound import UNIT_ROUNDOFF, fft_difference_bound, gamma
from tests.test_rust_core.pitch_trace import LAG_DECISIONS, WINDOWED_SAMPLE, trace_estimate_f0
from tests.test_rust_core.test_numeric_parity import _polyfit_bounds
from vocal_analyzer.realtime import quality
from vocal_analyzer.realtime.models import RealtimeQualityEstimate

# Each of libm's and the platform's log2 and log10 is within one ulp of the true value.
LOG_ULPS = 2 * 2 * UNIT_ROUNDOFF
# Safety factor for the second-order terms the first-order bounds drop.
SECOND_ORDER = 1 + 1e-6


@dataclass
class QualityTrace:
    result: RealtimeQualityEstimate
    ties: set[str] = field(default_factory=set)
    # The reference's unrounded values, where it reached them.
    periodicity: float | None = None
    brightness: float | None = None
    slope: float | None = None
    # Bounds on |Rust - reference| for the unrounded values.
    periodicity_tolerance: float = 0.0
    brightness_tolerance: float = 0.0
    slope_tolerance: float = 0.0
    level_gate_margin: float = math.inf


def rounding_tie(value: float, tolerance: float, ndigits: int) -> bool:
    """Whether ``round(value, ndigits)`` can change within ``tolerance`` of ``value``."""
    scale = 10.0**ndigits
    boundary = (math.floor(value * scale) + 0.5) / scale
    return abs(value - boundary) <= tolerance + 8 * UNIT_ROUNDOFF * abs(value)


def _spectral_bounds(centered: np.ndarray, rate: int, trace: QualityTrace) -> None:
    """Tolerances on brightness and slope, and the bins whose validity could flip."""
    n = len(centered)
    windowed = centered * np.hanning(n)
    power = np.square(np.abs(np.fft.rfft(windowed)))
    freqs = np.fft.rfftfreq(n, d=1.0 / rate)
    error = fft_difference_bound(n, math.sqrt(n) * float(np.linalg.norm(windowed)))
    error += math.sqrt(n) * WINDOWED_SAMPLE * float(np.linalg.norm(centered))
    bin_error = 2 * np.sqrt(power) * error + error**2 + 6 * UNIT_ROUNDOFF * power
    valid = (freqs > 80.0) & np.isfinite(power) & (power > 0)
    if np.any((freqs > 80.0) & (power <= bin_error)):
        trace.ties.add("valid bins")
    if np.count_nonzero(valid) < 2:
        # Below two bins the reference has no slope: the trace stops where it does.
        return
    p, e = power[valid], bin_error[valid]
    bright = freqs[valid] >= quality.BRIGHTNESS_SPLIT_HZ
    total = float(np.sum(p))
    total_error = float(np.sum(e)) + 2 * gamma(len(p)) * total
    upper = float(np.sum(p[bright]))
    upper_error = float(np.sum(e[bright])) + 2 * gamma(len(p)) * upper
    brightness = upper / total
    if total <= total_error:
        # The ratio's bound needs T > dT: undetermined, a tie on the valid bins.
        trace.ties.add("valid bins")
        trace.brightness_tolerance = trace.slope_tolerance = math.inf
        return
    trace.brightness_tolerance = SECOND_ORDER * (
        (upper_error + brightness * total_error) / (total - total_error)
        + 2 * UNIT_ROUNDOFF * brightness
    )

    x, y = np.log2(freqs[valid]), 10.0 * np.log10(p)
    # A bin within its bound of zero has no bound on its log: a valid-bin tie.
    relative = np.divide(e, p - e, out=np.full(len(p), math.inf), where=p > e)
    dy = (10.0 / math.log(10.0)) * relative + 10.0 * LOG_ULPS * np.abs(np.log10(p))
    dy += 2 * UNIT_ROUNDOFF * np.abs(y)
    dx = LOG_ULPS * np.abs(x)
    dx_centered, dy_centered = x - np.mean(x), y - np.mean(y)
    sxx = float(np.sum(dx_centered**2))
    slope = float(np.sum(dx_centered * dy_centered)) / sxx
    from_y = float(np.sum(np.abs(dx_centered) * dy)) / sxx
    from_x = float(np.sum(np.abs(dy_centered - 2 * slope * dx_centered) * dx)) / sxx
    solver = float(_polyfit_bounds(x, y)[0])
    trace.slope_tolerance = SECOND_ORDER * (from_y + from_x + solver)


def _derive(trace: QualityTrace, samples: np.ndarray, rate: int) -> RealtimeQualityEstimate:
    """The estimate in ``estimate_live_quality``'s order, from the trace's own values."""
    mono = np.asarray(samples, dtype=np.float64)
    if len(mono) / rate < quality.MIN_QUALITY_WINDOW_S:
        return RealtimeQualityEstimate(confidence="unavailable", reasons=("warming_up",))
    centered = mono - float(np.mean(mono))
    rms = float(np.sqrt(np.mean(np.square(centered)))) if len(centered) else 0.0
    trace.level_gate_margin = abs(rms - 1e-4) / 1e-4
    if rms == 1e-4:
        # Centring and the mean square run in the reference's order: exact, so a tie is
        # only an rms equal to the threshold.
        trace.ties.add("level gate")
    if rms <= 1e-4:
        return RealtimeQualityEstimate(confidence="unavailable", reasons=("insufficient_signal",))
    pitch = trace_estimate_f0(centered, sample_rate_hz=rate, min_confidence=0.0)
    periodicity = trace.periodicity = pitch.result.confidence
    tolerance = trace.periodicity_tolerance = pitch.tolerance
    if pitch.unsettled & set(LAG_DECISIONS):
        trace.ties.add("pitch lag")
    if abs(periodicity - quality.DEFAULT_PERIODICITY_FLOOR) <= tolerance:
        trace.ties.add("periodicity floor")
    if periodicity < quality.DEFAULT_PERIODICITY_FLOOR:
        return RealtimeQualityEstimate(confidence="unavailable", reasons=("low_snr",))
    if abs(periodicity - 0.60) <= tolerance:
        trace.ties.add("confidence label")
    if rounding_tie(periodicity, tolerance, 3):
        trace.ties.add("periodicity rounding")
    _spectral_bounds(centered, rate, trace)
    brightness, slope = quality._spectral_proxies(centered, rate)
    trace.brightness, trace.slope = brightness, slope
    if brightness is None or slope is None:
        return RealtimeQualityEstimate(confidence="unavailable", reasons=("insufficient_signal",))
    if rounding_tie(brightness, trace.brightness_tolerance, 3):
        trace.ties.add("brightness rounding")
    if rounding_tie(slope, trace.slope_tolerance, 3):
        trace.ties.add("slope rounding")
    return RealtimeQualityEstimate(
        confidence="moderate" if periodicity >= 0.60 else "low",
        reasons=("live_preview", "experimental"),
        periodicity=round(periodicity, 3),
        brightness=round(brightness, 3),
        spectral_slope_db_per_octave=round(slope, 3),
    )


def trace_live_quality(samples: np.ndarray, *, sample_rate_hz: int) -> QualityTrace:
    """The reference's estimate for an analyzer call (default window and floor).

    The trace derives the estimate itself and asserts it equals the reference's.
    """
    result = quality.estimate_live_quality(samples, sample_rate_hz=sample_rate_hz)
    trace = QualityTrace(result)
    derived = _derive(trace, samples, sample_rate_hz)
    assert derived == result, (derived, result)
    return trace
