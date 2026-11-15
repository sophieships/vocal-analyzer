"""The reference LPC formant pick's poles, their error bounds and their ties.

``trace_frame_formants`` re-derives ``realtime/formant_peaks.py`` ``_frame_candidates``
in the reference's operation order, carrying an error bound through the window, the
autocorrelation, the Levinson recursion and the companion-matrix eigenvalues, and records
every evaluated strict comparison whose operands lie within their bound of the threshold
or of each other (a tie), per decision. It returns its own outcome, order, coefficients
and candidates next to the reference's, and the parity test asserts they agree before
trusting the bounds, derived in ``test_formant_peaks_parity.py``.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations, pairwise

import numpy as np
import scipy.linalg

from tests.test_rust_core.fft_bound import gamma
from vocal_analyzer.realtime import formant_peaks
from vocal_analyzer.realtime.formant_peaks import SHIPPED_PEAK_FILTER, PeakFilter, PoleCandidate

UNIT_ROUNDOFF = 2.0**-53
# Two Hamming windows differ by at most 2**-51 per weight (test_numeric_parity.py).
WINDOW_WEIGHT = 2.0**-51
# atan2 (or log) within one ulp on each side, then a product and a quotient on each.
SCALAR_SLACK = 8 * UNIT_ROUNDOFF
LEVINSON_ERROR_FLOOR = 1e-12

# Ties that change the fitted polynomial or which root is which: nothing downstream of
# them is compared. "root cluster" also covers the ``imag <= 0`` filter: a simple real
# root of a real polynomial stays real, so only two roots meeting can change it.
FIT_DECISIONS = ("energy", "reflection", "error floor", "root cluster")
# Pole verdict thresholds, and the sort: they change a verdict, the outcome and F1-F3.
VERDICT_DECISIONS = (
    "frequency floor",
    "formant ceiling",
    "bandwidth floor",
    "bandwidth cap",
    "candidate order",
)


@dataclass
class FormantTrace:
    # The trace's own derivation.
    outcome: str
    order: int
    candidates: tuple[PoleCandidate, ...] = ()
    coefficients: np.ndarray | None = None
    # Ties per decision, counting every evaluated comparison within its bound.
    ties: Counter[str] = field(default_factory=Counter)
    # Per candidate, in frequency order: bounds on |Rust - reference| frequency and
    # bandwidth, and whether its verdict is tied.
    frequency_tolerances: list[float] = field(default_factory=list)
    bandwidth_tolerances: list[float] = field(default_factory=list)
    verdict_ties: list[bool] = field(default_factory=list)
    # What the reference itself returned, for the self-check.
    reference: tuple[str, int, tuple[PoleCandidate, ...]] = ("", 0, ())
    reference_coefficients: np.ndarray | None = None
    max_relative_coefficient_bound: float = 0.0
    max_root_bound: float = 0.0

    def agrees_with_reference(self) -> bool:
        same_coefficients = (self.coefficients is None) == (
            self.reference_coefficients is None
        ) and (
            self.coefficients is None
            or np.array_equal(self.coefficients, self.reference_coefficients)
        )
        derived = (self.outcome, self.order, self.candidates)
        return derived == self.reference and same_coefficients

    def formant_tolerances(self) -> tuple[float, float, float]:
        accepted = [
            tolerance
            for candidate, tolerance in zip(self.candidates, self.frequency_tolerances, strict=True)
            if candidate.verdict == "accepted"
        ]
        return accepted[0], accepted[1], accepted[2]


def _lagged_sums(a: np.ndarray, b: np.ndarray, max_lag: int) -> np.ndarray:
    """``sum_i a[i + k] b[i]`` for ``k`` in ``0..max_lag``."""
    return np.correlate(a, b, mode="full")[len(a) - 1 : len(a) + max_lag]


def autocorrelation_bounds(windowed: np.ndarray, d_windowed: np.ndarray, order: int) -> np.ndarray:
    """Bound on each lag's difference: the windows' term plus two summation orders."""
    n = len(windowed)
    magnitude = np.abs(windowed)
    exact_terms = _lagged_sums(magnitude, magnitude, order)
    perturbation = (
        _lagged_sums(magnitude, d_windowed, order)
        + _lagged_sums(d_windowed, magnitude, order)
        + _lagged_sums(d_windowed, d_windowed, order)
    )
    lags = np.arange(len(exact_terms))
    summation = np.array([gamma(n - int(lag)) for lag in lags])
    return perturbation + summation * (2 * exact_terms + perturbation)


class _Sources:
    """Perturbation sources: each has a bound on how far the two sides' values differ."""

    def __init__(self, size: int) -> None:
        self.bounds = np.zeros(size)
        self.count = 0

    def add(self, bound: float) -> np.ndarray:
        unit = np.zeros(len(self.bounds))
        unit[self.count] = 1.0
        self.bounds[self.count] = bound
        self.count += 1
        return unit

    def bound(self, tangent: np.ndarray) -> float:
        return float(np.abs(tangent) @ self.bounds)


def _levinson(
    trace: FormantTrace, r: np.ndarray, dr: np.ndarray, order: int
) -> tuple[np.ndarray | None, np.ndarray, _Sources]:
    """The reference recursion on its own values, with each coefficient's sensitivity to
    every perturbation source (``tangents[j]`` is d coeffs[j] / d source)."""
    u = UNIT_ROUNDOFF
    sources = _Sources(len(r) + order * (order + 5) // 2 + 3 * order)
    r_tangents = np.array([sources.add(float(bound)) for bound in dr])
    tangents = np.zeros((order + 1, len(sources.bounds)))
    if abs(float(r[0])) <= dr[0]:
        trace.ties["energy"] += 1
    if len(r) <= order or r[0] <= 0:
        return None, tangents, sources
    error, error_tangent = float(r[0]), r_tangents[0].copy()
    coeffs = np.zeros(order + 1, dtype=np.float64)
    coeffs[0] = 1.0
    for index in range(1, order + 1):
        a, lagged = coeffs[1:index], r[index - 1 : 0 : -1]
        dot_tangent = tangents[1:index].T @ lagged + r_tangents[index - 1 : 0 : -1].T @ a
        acc = float(r[index] + np.dot(a, lagged))
        # Two dot orders, each within gamma of the exact sum, and the addition's rounding.
        local = 2 * gamma(max(index - 1, 1)) * float(np.sum(np.abs(a * lagged))) + 2 * u * abs(acc)
        acc_tangent = r_tangents[index] + dot_tangent + sources.add(local)
        reflection = -acc / error
        k_tangent = -(acc_tangent * error - acc * error_tangent) / error**2 + sources.add(
            2 * u * abs(reflection)
        )
        if abs(abs(reflection) - 1.0) <= sources.bound(k_tangent):
            trace.ties["reflection"] += 1
        if not math.isfinite(reflection) or abs(reflection) >= 1.0:
            return None, tangents, sources
        previous, previous_tangents = coeffs.copy(), tangents.copy()
        coeffs[index] = reflection
        tangents[index] = k_tangent
        for j in range(1, index):
            step = reflection * previous[index - j]
            coeffs[j] = previous[j] + step
            tangents[j] = (
                previous_tangents[j]
                + k_tangent * previous[index - j]
                + reflection * previous_tangents[index - j]
                + sources.add(2 * u * abs(step) + 2 * u * abs(coeffs[j]))
            )
        square = reflection * reflection
        remaining = 1.0 - square
        previous_error = error
        error *= remaining
        rounding = previous_error * 2 * u * square + previous_error * 2 * u * abs(remaining)
        error_tangent = (
            error_tangent * remaining
            - 2 * reflection * previous_error * k_tangent
            + sources.add(rounding + 2 * u * abs(error))
        )
        if abs(error - LEVINSON_ERROR_FLOOR) <= sources.bound(error_tangent):
            trace.ties["error floor"] += 1
        if error <= LEVINSON_ERROR_FLOOR or not math.isfinite(error):
            return None, tangents, sources
    return coeffs, tangents, sources


def _companion(coeffs: np.ndarray) -> np.ndarray:
    """``np.roots``'s companion matrix."""
    n = len(coeffs) - 1
    matrix = np.diag(np.ones(n - 1), -1)
    matrix[0, :] = -coeffs[1:] / coeffs[0]
    return matrix


def eispack_balance_scale(matrix: np.ndarray) -> np.ndarray:
    """The diagonal scaling EISPACK ``balanc`` (radix 2) picks, as ``roots.rs`` runs it."""
    h = matrix.copy()
    n = len(h)
    scale = np.ones(n)
    converged = False
    while not converged:
        converged = True
        for i in range(n):
            c = r = 0.0
            for j in range(n):
                if j != i:
                    c += abs(h[j, i])
                    r += abs(h[i, j])
            if c == 0.0 or r == 0.0:
                continue
            f, s = 1.0, c + r
            while c < r / 2.0:
                f, c = f * 2.0, c * 4.0
            while c >= r * 2.0:
                f, c = f / 2.0, c / 4.0
            if (c + r) / f < 0.95 * s:
                converged = False
                scale[i] *= f
                h[i, :] /= f
                h[:, i] *= f
    return scale


def root_bounds(
    coeffs: np.ndarray, tangents: np.ndarray, sources: _Sources, roots: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per root: bounds on the difference of the root, of its angle and of log|root|.

    The coefficients' perturbation moves a simple root by -sum_j da_j z**(p-j) / p'(z),
    combined over each source's signed sensitivities; each eigensolver adds its backward
    error through the root's condition number in its balanced companion matrix."""
    degree = len(coeffs) - 1
    companion = _companion(coeffs)
    lapack_balanced, (lapack_scale, permutation) = scipy.linalg.matrix_balance(
        companion, permute=True, scale=True, separate=True
    )
    assert np.array_equal(permutation, np.arange(degree))
    eispack_scale = eispack_balance_scale(companion)
    eispack_balanced = companion * eispack_scale[None, :] / eispack_scale[:, None]
    scalings = [
        (lapack_scale, float(np.linalg.norm(lapack_balanced))),
        (eispack_scale, float(np.linalg.norm(eispack_balanced))),
    ]
    derivative = np.polyder(coeffs)
    bounds, angle_bounds, log_bounds = [], [], []
    for root in roots:
        slope = np.polyval(derivative, root)
        powers = root ** np.arange(degree, -1, -1)
        # d root / d source for every source. np.einsum runs NumPy's own loop: OpenBLAS
        # spreads a complex matrix-vector product of this size over every core, and on a
        # loaded Linux host each call then waits about 10 ms for its threads.
        root_tangent = -np.einsum("i,ij->j", powers, tangents) / slope
        right = root ** np.arange(degree - 1, -1, -1)
        # Left eigenvector: the Horner partial sums of the polynomial at the root.
        left = np.empty(degree, dtype=np.complex128)
        left[0] = coeffs[0]
        for j in range(1, degree):
            left[j] = root * left[j - 1] + coeffs[j]
        eigen = sum(
            degree
            * UNIT_ROUNDOFF
            * norm
            * float(np.linalg.norm(right / scale) * np.linalg.norm(left * scale))
            / abs(slope)
            for scale, norm in scalings
        )
        relative = root_tangent / root
        modulus = abs(root)
        bounds.append(sources.bound(np.abs(root_tangent)) + eigen)
        angle_bounds.append(sources.bound(np.imag(relative)) + eigen / modulus)
        log_bounds.append(sources.bound(np.real(relative)) + eigen / modulus)
    return np.array(bounds), np.array(angle_bounds), np.array(log_bounds)


def _verdict_ties(
    frequency: float,
    d_frequency: float,
    bandwidth: float,
    d_bandwidth: float,
    ceiling: float,
    peak_filter: PeakFilter,
) -> list[str]:
    """``PeakFilter.verdict``'s comparisons that some point of the box (f +- df) x
    (B +- dB) evaluates and whose operand lies within its bound of the threshold."""
    ties = []
    floor = formant_peaks.MIN_CANDIDATE_FREQUENCY_HZ
    if not (math.isfinite(d_frequency) and math.isfinite(d_bandwidth)):
        return ["frequency floor"]
    if abs(frequency - floor) <= d_frequency:
        ties.append("frequency floor")
    passes_floor = frequency + d_frequency > floor
    if passes_floor and abs(frequency - ceiling) <= d_frequency:
        ties.append("formant ceiling")
    in_band = passes_floor and frequency - d_frequency < ceiling
    if in_band and abs(bandwidth - peak_filter.min_bandwidth_hz) <= d_bandwidth:
        ties.append("bandwidth floor")
    above_floor = in_band and bandwidth + d_bandwidth > peak_filter.min_bandwidth_hz
    if above_floor and abs(bandwidth - peak_filter.max_bandwidth_hz) <= d_bandwidth:
        ties.append("bandwidth cap")
    return ties


def trace_frame_formants(
    frame: np.ndarray,
    *,
    sample_rate_hz: int,
    formant_ceiling_hz: float,
    min_rms: float,
    peak_filter: PeakFilter = SHIPPED_PEAK_FILTER,
) -> FormantTrace:
    trace = _derive(frame, sample_rate_hz, formant_ceiling_hz, min_rms, peak_filter)
    trace.reference = formant_peaks._frame_candidates(
        frame,
        sample_rate_hz=sample_rate_hz,
        formant_ceiling_hz=formant_ceiling_hz,
        min_rms=min_rms,
        peak_filter=peak_filter,
    )
    if trace.order >= 3 and trace.outcome != "below_level":
        trace.reference_coefficients = formant_peaks._lpc_coefficients(
            _windowed(frame), trace.order
        )
    return trace


def _windowed(frame: np.ndarray) -> np.ndarray:
    centered = frame - float(np.mean(frame))
    emphasized = np.append(centered[0], centered[1:] - (0.97 * centered[:-1]))
    return emphasized * np.hamming(len(emphasized))


def _derive(
    frame: np.ndarray,
    rate: int,
    formant_ceiling_hz: float,
    min_rms: float,
    peak_filter: PeakFilter,
) -> FormantTrace:
    centered = frame - float(np.mean(frame))
    # The level gate's operands are bit-identical on both sides (pairwise means).
    if float(np.sqrt(np.mean(np.square(centered)))) <= max(min_rms, 1e-4):
        return FormantTrace("below_level", 0)
    emphasized = np.append(centered[0], centered[1:] - (0.97 * centered[:-1]))
    windowed = emphasized * np.hamming(len(emphasized))
    order = min(formant_peaks._lpc_order(rate), len(windowed) // 2 - 1)
    if order < 3:
        return FormantTrace("lpc_failed", order)
    trace = FormantTrace("lpc_failed", order)
    d_windowed = np.abs(emphasized) * WINDOW_WEIGHT + 2 * UNIT_ROUNDOFF * np.abs(windowed)
    r = np.correlate(windowed, windowed, mode="full")[len(windowed) - 1 : len(windowed) + order]
    dr = autocorrelation_bounds(windowed, d_windowed, order)
    coeffs, tangents, sources = _levinson(trace, r, dr, order)
    trace.coefficients = coeffs
    if coeffs is None:
        return trace
    coefficient_bounds = np.abs(tangents) @ sources.bounds
    trace.max_relative_coefficient_bound = float(np.max(coefficient_bounds / np.abs(coeffs)))
    roots = np.roots(coeffs)
    dz, d_angle, d_log = root_bounds(coeffs, tangents, sources, roots)
    trace.max_root_bound = float(np.max(dz))
    for i, j in combinations(range(len(roots)), 2):
        if abs(roots[i] - roots[j]) <= dz[i] + dz[j]:
            trace.ties["root cluster"] += 1
    traced = []
    for root, bound, angle_bound, log_bound in zip(roots, dz, d_angle, d_log, strict=True):
        if np.imag(root) <= 0:
            continue
        if not bound < abs(root):
            # First-order bounds need the root to stay away from zero.
            trace.ties["root cluster"] += 1
        frequency = float(np.angle(root) * rate / (2.0 * math.pi))
        bandwidth = -rate * math.log(abs(root)) / math.pi
        d_frequency = rate / (2.0 * math.pi) * angle_bound + SCALAR_SLACK * abs(frequency)
        # hypot within one ulp on each side moves log|root| by up to 2u.
        d_bandwidth = rate / math.pi * (log_bound + 2 * UNIT_ROUNDOFF) + SCALAR_SLACK * abs(
            bandwidth
        )
        verdict = peak_filter.verdict(frequency, bandwidth, formant_ceiling_hz)
        tied = _verdict_ties(
            frequency, d_frequency, bandwidth, d_bandwidth, formant_ceiling_hz, peak_filter
        )
        trace.ties.update(tied)
        traced.append(
            (PoleCandidate(frequency, bandwidth, verdict), d_frequency, d_bandwidth, tied)
        )
    traced.sort(key=lambda entry: entry[0].frequency_hz)
    trace.candidates = tuple(entry[0] for entry in traced)
    trace.frequency_tolerances = [entry[1] for entry in traced]
    trace.bandwidth_tolerances = [entry[2] for entry in traced]
    trace.verdict_ties = [bool(entry[3]) for entry in traced]
    for (first, d_first, *_), (second, d_second, *_) in pairwise(traced):
        if second.frequency_hz - first.frequency_hz <= d_first + d_second:
            trace.ties["candidate order"] += 1
    accepted = sum(1 for candidate in trace.candidates if candidate.verdict == "accepted")
    trace.outcome = "formants" if accepted >= 3 else "too_few_candidates"
    return trace
