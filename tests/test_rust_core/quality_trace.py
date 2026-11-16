"""The reference live-quality estimate's decisions, their tolerances and their ties.

``trace_live_quality`` follows ``realtime/quality.py`` ``estimate_live_quality`` on the
reference's own values, its spectral proxies included, and counts, per decision, every
comparison and rounding a difference within the tolerance could flip. It asserts that
its own spectral proxies and estimate equal the reference's. The bounds are derived in
``test_quality_parity.py``.
"""

from __future__ import annotations

import math
from collections import Counter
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
# Ties on the spectral decisions (a bin's ``power > 0``, the total's ``<= 0``):
# brightness and the slope may then differ, and, with a spectral availability tie or a
# total-power tie, exist on one side only.
SPECTRAL_TIES = ("valid bins", "spectral availability", "total power")


@dataclass
class QualityTrace:
    result: RealtimeQualityEstimate
    # Tied comparisons per decision.
    ties: Counter[str] = field(default_factory=Counter)
    # The reference's unrounded values, where it reached them.
    periodicity: float | None = None
    brightness: float | None = None
    slope: float | None = None
    # Bounds on |Rust - reference| for the unrounded values.
    periodicity_tolerance: float = 0.0
    brightness_tolerance: float = 0.0
    slope_tolerance: float = 0.0
    level_gate_margin: float = math.inf
    # Where a bin's ``power > 0`` ties: the frequencies, the powers, their bounds, the
    # reference's valid bins and the tied ones, for ``proxies_from_bins`` and
    # ``proxy_tolerances``.
    tied_spectrum: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None = None

    def tied(self, *decisions: str) -> bool:
        return any(self.ties[decision] for decision in decisions)


def rounding_tie(value: float, tolerance: float, ndigits: int) -> bool:
    """Whether ``round(value, ndigits)`` can change within ``tolerance`` of ``value``."""
    scale = 10.0**ndigits
    boundary = (math.floor(value * scale) + 0.5) / scale
    return abs(value - boundary) <= tolerance + 8 * UNIT_ROUNDOFF * abs(value)


def _spectral_proxies(
    centered: np.ndarray, rate: int, trace: QualityTrace
) -> tuple[float | None, float | None]:
    """``quality._spectral_proxies`` in its order, with the bounds and the ties."""
    n = len(centered)
    windowed = centered * np.hanning(n)
    power = np.square(np.abs(np.fft.rfft(windowed)))
    freqs = np.fft.rfftfreq(n, d=1.0 / rate)
    error = fft_difference_bound(n, math.sqrt(n) * float(np.linalg.norm(windowed)))
    error += math.sqrt(n) * WINDOWED_SAMPLE * float(np.linalg.norm(centered))
    bin_error = 2 * np.sqrt(power) * error + error**2 + 6 * UNIT_ROUNDOFF * power
    valid = (freqs > 80.0) & np.isfinite(power) & (power > 0)
    # One ``power > 0`` per bin above 80 Hz, tied where the power is within its bound
    # of zero.
    tied = (freqs > 80.0) & (power <= bin_error)
    trace.ties["valid bins"] += int(np.count_nonzero(tied))
    if np.any(tied):
        trace.tied_spectrum = (freqs, power, bin_error, valid, tied)
    # The estimate needs two valid bins for the slope; Rust's count lies between the
    # untied valid bins and the valid or tied ones.
    if np.count_nonzero(valid & ~tied) < 2 <= np.count_nonzero(valid | tied):
        trace.ties["spectral availability"] += 1
    if not np.any(valid):
        return None, None
    total_power = float(np.sum(power[valid]))
    brightness_tolerance, slope_tolerance = proxy_tolerances(freqs, power, bin_error, valid)
    # ``total_power <= 0`` is undetermined when T <= dT, and so is the ratio's bound.
    if math.isinf(brightness_tolerance):
        trace.ties["total power"] += 1
    if total_power <= 0 or not math.isfinite(total_power):
        return None, None
    upper = float(np.sum(power[valid & (freqs >= quality.BRIGHTNESS_SPLIT_HZ)]))
    brightness = float(upper / total_power)
    trace.brightness_tolerance = brightness_tolerance
    fit_freqs = freqs[valid]
    fit_power_db = 10.0 * np.log10(power[valid])
    if len(fit_freqs) < 2:
        return brightness, None
    slope, _intercept = np.polyfit(np.log2(fit_freqs), fit_power_db, deg=1)
    if not math.isfinite(float(slope)):
        return brightness, None
    trace.slope_tolerance = slope_tolerance
    return brightness, float(slope)


def proxy_tolerances(
    freqs: np.ndarray, power: np.ndarray, bin_error: np.ndarray, valid: np.ndarray
) -> tuple[float, float]:
    """Bounds on |Rust - reference| for the unrounded brightness and slope the valid-bin
    mask ``valid`` gives; both infinite when the total power's sign is undetermined
    (T <= dT), and the slope's when fewer than two bins are valid."""
    p, e = power[valid], bin_error[valid]
    total_power = float(np.sum(p))
    total_error = float(np.sum(e)) + 2 * gamma(len(p)) * total_power
    if not total_power > total_error:
        return math.inf, math.inf
    bright = freqs[valid] >= quality.BRIGHTNESS_SPLIT_HZ
    upper = float(np.sum(power[valid & (freqs >= quality.BRIGHTNESS_SPLIT_HZ)]))
    brightness = float(upper / total_power)
    upper_error = float(np.sum(e[bright])) + 2 * gamma(len(p)) * upper
    brightness_tolerance = SECOND_ORDER * (
        (upper_error + brightness * total_error) / (total_power - total_error)
        + 2 * UNIT_ROUNDOFF * brightness
    )
    if len(p) < 2:
        return brightness_tolerance, math.inf
    return brightness_tolerance, _slope_tolerance(freqs[valid], p, e)


def proxies_from_bins(
    freqs: np.ndarray, power: np.ndarray, valid: np.ndarray
) -> tuple[float | None, float | None]:
    """``quality._spectral_proxies`` from its valid-bin mask on, in its expressions.

    ``trace_live_quality`` asserts it gives the reference's result on the reference's
    mask; ``tie_alternatives`` calls it with tied bins decided the other way.
    """
    if not np.any(valid):
        return None, None
    total_power = float(np.sum(power[valid]))
    if total_power <= 0 or not math.isfinite(total_power):
        return None, None
    brightness = float(np.sum(power[valid & (freqs >= quality.BRIGHTNESS_SPLIT_HZ)]) / total_power)
    fit_freqs = freqs[valid]
    fit_power_db = 10.0 * np.log10(power[valid])
    if len(fit_freqs) < 2:
        return brightness, None
    slope, _intercept = np.polyfit(np.log2(fit_freqs), fit_power_db, deg=1)
    if not math.isfinite(float(slope)):
        return brightness, None
    return brightness, float(slope)


def _slope_tolerance(fit_freqs: np.ndarray, p: np.ndarray, e: np.ndarray) -> float:
    """Bound on the least-squares slope's difference, from the bins' power bounds."""
    x, y = np.log2(fit_freqs), 10.0 * np.log10(p)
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
    return SECOND_ORDER * (from_y + from_x + solver)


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
        trace.ties["level gate"] += 1
    if rms <= 1e-4:
        return RealtimeQualityEstimate(confidence="unavailable", reasons=("insufficient_signal",))
    pitch = trace_estimate_f0(centered, sample_rate_hz=rate, min_confidence=0.0)
    periodicity = trace.periodicity = pitch.result.confidence
    tolerance = trace.periodicity_tolerance = pitch.tolerance
    trace.ties["pitch lag"] += len(pitch.unsettled & set(LAG_DECISIONS))
    if abs(periodicity - quality.DEFAULT_PERIODICITY_FLOOR) <= tolerance:
        trace.ties["periodicity floor"] += 1
    if periodicity < quality.DEFAULT_PERIODICITY_FLOOR:
        return RealtimeQualityEstimate(confidence="unavailable", reasons=("low_snr",))
    if abs(periodicity - 0.60) <= tolerance:
        trace.ties["confidence label"] += 1
    if rounding_tie(periodicity, tolerance, 3):
        trace.ties["periodicity rounding"] += 1
    brightness, slope = _spectral_proxies(centered, rate, trace)
    assert (brightness, slope) == quality._spectral_proxies(centered, rate)
    if trace.tied_spectrum is not None:
        freqs, power, _bin_error, valid, _tied = trace.tied_spectrum
        assert proxies_from_bins(freqs, power, valid) == (brightness, slope)
    trace.brightness, trace.slope = brightness, slope
    if brightness is None or slope is None:
        return RealtimeQualityEstimate(confidence="unavailable", reasons=("insufficient_signal",))
    if rounding_tie(brightness, trace.brightness_tolerance, 3):
        trace.ties["brightness rounding"] += 1
    if rounding_tie(slope, trace.slope_tolerance, 3):
        trace.ties["slope rounding"] += 1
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
