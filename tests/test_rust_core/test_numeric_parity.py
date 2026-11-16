"""The Rust NumPy helpers and roundings reproduce NumPy and Python on replay inputs.

Exact (compared bit for bit, NaN included):

- ``mean``, ``std``, ``median`` and ``percentile`` over contiguous float64 arrays. NumPy's
  order is fixed there: a pairwise sum (``numeric::sum``), the mean of squared
  deviations, a sort and ``_lerp``. Inputs: every 20 ms and 80 ms window of the 16 kHz
  decimated replay streams, every trailing 2 s run (up to 100 values) of the voiced pitch
  values the reference estimator reads from each 20 ms replay stream, and edge cases.
  The one order not matched is where NumPy's partition puts -0.0 against 0.0, which
  can flip the sign of a zero median or percentile; pitch and formant values are
  positive.
- ``rfftfreq``: one division and one product per bin, in NumPy's order.
- ``round`` (Python's, on a float) and ``numpy_round`` (``np.round``, which
  ``np.float64.__round__`` calls), including ties.

To rounding:

- ``hanning`` and ``hamming``: the same expression, but ``cos`` comes from ``libm`` in
  the port and from the platform in NumPy. Each is within one ulp of the true cosine, so
  the two differ by at most 2 ulp(|cos|) <= 2 * 2**-53 before the scale by 0.5 or 0.46,
  and the final add adds at most one ulp of the window value (<= 2**-52): the tolerance
  is 2**-52 + 2**-52 = 2**-51 absolute. Measured on macOS arm64 (NumPy 2.4.4) over every
  length up to 6,000: 1,091,798 of 36,006,000 window values differ (3.0%), the largest
  by 1.1e-16 (2**-53).
- ``polyfit`` (degree 1): NumPy solves the column-scaled least-squares problem by SVD,
  the port by the centred closed form. For a solver with relative backward error eps,
  the least-squares perturbation bound (Golub and Van Loan, Thm 5.3.1) is
  ||dx|| / ||x|| <= eps * (2 * kappa / cos(theta) + tan(theta) * kappa**2), kappa the
  condition number of the column-scaled design matrix and sin(theta) = ||r|| / ||y||.
  With eps = gamma_m (the summation error over the m points) for each side, coefficient
  i may differ by 2 * gamma_m * (2 kappa / cos theta + tan theta kappa**2) * ||x_s|| /
  scale_i, x_s the scaled solution. Inputs: the live quality fit (log2 frequency against
  power in dB over the bins above 80 Hz of every 120 ms window of each 20 ms replay
  stream) and the resonance fit of F1-F3 against 1, 2, 3 on the formant medians the
  reference resonance accumulator reports for the 16 kHz streams. Measured on macOS
  arm64: 1,323 of 1,328 quality slopes differ, the largest by 4.3e-14 dB per octave
  (3e-5 of its bound); 1,154 of 1,158 resonance slopes differ, the largest by 1.4e-12 Hz
  (12% of its bound). Intercepts are within the same fractions of their bounds.
"""

from __future__ import annotations

import math
from collections.abc import Iterator

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.foundation_frames import (
    analyzer_windows,
    decimated,
    pitch_values,
    twenty_ms_streams,
)
from tests.test_rust_core.replay import ReplayStream
from vocal_analyzer.realtime.analyzer import PITCH_WINDOW_S, QUALITY_WINDOW_S
from vocal_analyzer.realtime.resonance import StreamingResonanceAccumulator

STREAMS = twenty_ms_streams()
IDS = [stream.name for stream in STREAMS]
ROLLING_VALUES = 100  # rolling_window_s 2.0 at a 20 ms packet hop
PERCENTS = [5, 25, 50, 75, 95]
UNIT_ROUNDOFF = 2.0**-53


def _bits(value: float | np.ndarray) -> bytes:
    return np.asarray(value, dtype=np.float64).tobytes()


def _assert_reductions_match(values: np.ndarray) -> None:
    assert _bits(vocal_analyzer_core.mean(values)) == _bits(np.mean(values))
    assert _bits(vocal_analyzer_core.std(values)) == _bits(np.std(values))
    assert _bits(vocal_analyzer_core.median(values)) == _bits(np.median(values))
    expected = np.percentile(values, PERCENTS)
    assert _bits(vocal_analyzer_core.percentile(values, PERCENTS)) == _bits(expected)


def _decimated_frames(stream: ReplayStream) -> Iterator[np.ndarray]:
    for windows in analyzer_windows(decimated(stream), (0.020, PITCH_WINDOW_S)):
        for window in windows.values():
            if len(window):
                yield window.astype(np.float64)


@pytest.mark.parametrize("stream", STREAMS, ids=IDS)
def test_reductions_are_bit_exact_on_decimated_frames(stream: ReplayStream) -> None:
    for frame in _decimated_frames(stream):
        _assert_reductions_match(frame)


@pytest.mark.parametrize("stream", STREAMS, ids=IDS)
def test_reductions_are_bit_exact_on_rolling_pitch_values(stream: ReplayStream) -> None:
    values = pitch_values(stream)
    for end in range(1, len(values) + 1):
        _assert_reductions_match(np.asarray(values[max(0, end - ROLLING_VALUES) : end]))


@pytest.mark.parametrize(
    "values",
    [
        [180.0],
        [180.0, 220.0],
        [200.0] * 7,
        [100.0, 100.0, 300.0, 300.0],  # every percentile lands on or between ties
        [1.0, 2.0, 3.0, 4.0, 5.0],  # virtual indexes 0.2, 1, 2, 3, 3.8
        [3.0, float("nan"), 1.0],
        [1e300, -1e300, 1.0],
    ],
)
def test_reductions_match_numpy_on_edge_cases(values: list[float]) -> None:
    with np.errstate(invalid="ignore", over="ignore"):
        _assert_reductions_match(np.asarray(values, dtype=np.float64))


def test_percentile_rejects_what_numpy_rejects() -> None:
    with pytest.raises(ValueError, match=r"Percentiles must be in the range \[0, 100\]"):
        np.percentile([1.0], [101])
    with pytest.raises(ValueError, match=r"Percentiles must be in the range \[0, 100\]"):
        vocal_analyzer_core.percentile([1.0], [101])


def test_cosine_windows_match_numpy_to_the_last_bit_of_cos() -> None:
    tolerance = 2.0**-51
    for length in range(6001):
        for ours, numpy_window in (
            (vocal_analyzer_core.hanning, np.hanning),
            (vocal_analyzer_core.hamming, np.hamming),
        ):
            actual, expected = ours(length), numpy_window(length)
            assert actual.shape == expected.shape
            assert np.all(np.abs(actual - expected) <= tolerance)


@pytest.mark.parametrize("rate", [16_000, 44_100, 48_000])
def test_rfftfreq_is_bit_exact_at_every_live_length(rate: int) -> None:
    for n in [*range(1, 400), 1102, 1200, 1280, 1920, 3528, 3840, 5292, 5760]:
        expected = np.fft.rfftfreq(n, d=1.0 / rate)
        assert _bits(vocal_analyzer_core.rfftfreq(n, d=1.0 / rate)) == _bits(expected)


def _polyfit_bounds(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Per-coefficient bound for two least-squares solvers, as the docstring derives it."""
    design = np.vander(x, 2)
    scale = np.sqrt(np.sum(design * design, axis=0))
    scaled = design / scale
    solution, *_ = np.linalg.lstsq(scaled, y, rcond=None)
    kappa = float(np.linalg.cond(scaled))
    residual = float(np.linalg.norm(y - scaled @ solution))
    sin_theta = min(residual / float(np.linalg.norm(y)), 1.0 - 1e-12)
    cos_theta = math.sqrt(1.0 - sin_theta**2)
    m = len(x)
    gamma = m * UNIT_ROUNDOFF / (1 - m * UNIT_ROUNDOFF)
    factor = 2 * kappa / cos_theta + (sin_theta / cos_theta) * kappa**2
    return 2 * gamma * factor * np.linalg.norm(solution) / scale


def _assert_polyfit_matches(x: np.ndarray, y: np.ndarray) -> None:
    expected = np.polyfit(x, y, deg=1)
    actual = vocal_analyzer_core.polyfit(x, y, 1)
    assert np.all(np.abs(actual - expected) <= _polyfit_bounds(x, y))


def _quality_fit_inputs(stream: ReplayStream) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    rate = stream.sample_rate_hz
    for windows in analyzer_windows(stream, (QUALITY_WINDOW_S,)):
        window = windows[QUALITY_WINDOW_S].astype(np.float64)
        if len(window) / rate < 0.080:
            continue
        centered = window - float(np.mean(window))
        power = np.square(np.abs(np.fft.rfft(centered * np.hanning(len(centered)))))
        freqs = np.fft.rfftfreq(len(centered), d=1.0 / rate)
        valid = (freqs > 80.0) & np.isfinite(power) & (power > 0)
        if np.count_nonzero(valid) >= 2:
            yield np.log2(freqs[valid]), 10.0 * np.log10(power[valid])


@pytest.mark.parametrize("stream", STREAMS, ids=IDS)
def test_polyfit_matches_numpy_on_the_live_quality_fit(stream: ReplayStream) -> None:
    for x, y in _quality_fit_inputs(stream):
        _assert_polyfit_matches(x, y)


def _formant_medians(stream: ReplayStream) -> Iterator[np.ndarray]:
    accumulator = StreamingResonanceAccumulator(sample_rate_hz=16_000)
    for chunk in decimated(stream).chunks():
        accumulator.add_samples(chunk)
        estimate = accumulator.metrics()
        if estimate.f1_median_hz is not None:
            yield np.array([estimate.f1_median_hz, estimate.f2_median_hz, estimate.f3_median_hz])


@pytest.mark.parametrize("stream", STREAMS, ids=IDS)
def test_polyfit_matches_numpy_on_the_resonance_dispersion_fit(stream: ReplayStream) -> None:
    indices = np.array([1.0, 2.0, 3.0])
    for formants in _formant_medians(stream):
        _assert_polyfit_matches(indices, formants)


def test_polyfit_ports_only_degree_one() -> None:
    with pytest.raises(ValueError, match="only deg=1"):
        vocal_analyzer_core.polyfit([1.0, 2.0, 3.0], [1.0, 4.0, 9.0], 2)


ROUNDING_TIES = [0.125, 0.375, 2.675, 0.285, 1.005, -0.05, -0.04, 2.5, 0.5, 1.5, -2.5]


def _rounding_inputs() -> np.ndarray:
    """Live rounded values, decimal ties and random floats of every magnitude."""
    rng = np.random.default_rng(1470)
    live = [value for stream in STREAMS for value in pitch_values(stream)]
    eighths = np.arange(-4000, 4000) / 8.0  # exact binary ties at 1, 2 and 3 digits
    thousandths = np.arange(-3000, 3000) / 1000.0 + 0.0005  # decimal ties, inexact
    random = rng.uniform(-1.0, 1.0, 5000) * 10.0 ** rng.integers(-6, 6, 5000)
    return np.concatenate([live, ROUNDING_TIES, eighths, thousandths, random])


@pytest.mark.parametrize("ndigits", [1, 2, 3])
def test_python_round_is_bit_exact(ndigits: int) -> None:
    for value in _rounding_inputs().tolist():
        assert _bits(vocal_analyzer_core.round(value, ndigits)) == _bits(round(value, ndigits))


def test_python_round_without_digits_returns_the_same_int() -> None:
    for value in _rounding_inputs().tolist():
        actual = vocal_analyzer_core.round(value)
        assert type(actual) is int and actual == round(value)


@pytest.mark.parametrize("decimals", [0, 1, 2, 3, -1])
def test_numpy_round_is_bit_exact(decimals: int) -> None:
    values = _rounding_inputs()
    expected = np.round(values, decimals)
    actual = np.array([vocal_analyzer_core.numpy_round(value, decimals) for value in values])
    assert _bits(actual) == _bits(expected)


def test_the_two_roundings_differ_where_python_and_numpy_differ() -> None:
    assert round(2.675, 2) == vocal_analyzer_core.round(2.675, 2) == 2.67
    assert round(np.float64(2.675), 2) == vocal_analyzer_core.numpy_round(2.675, 2) == 2.68
    assert vocal_analyzer_core.round(0.125, 2) == 0.12
    assert vocal_analyzer_core.round(-0.05, 1) == -0.1
