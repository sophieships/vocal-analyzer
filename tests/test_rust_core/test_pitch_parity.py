"""The Rust pitch estimator reproduces ``realtime/pitch.py`` on every call the analyzer makes.

Inputs (``analyzer_calls.py``): every ``estimate_f0``, ``frame_periodicity_at`` and
``has_lower_octave_spectral_support`` call the reference ``StreamingAnalyzer`` makes over
the 40 replay streams and 8 octave-scenario streams with every live metric enabled:
the analyzer's own 80 ms pitch windows with its priors, level gate and pitch bounds;
``quality.py``'s 120 ms windows with ``min_confidence=0``; ``resonance.py``'s 16 kHz
LPC frames. ``formant_peaks.py``'s call is wrapped too but the live path never makes it.
Each call is repeated through the binding with the same arguments.

``estimate_f0``. Exact by construction: the centring and the mean square (pairwise
``np.mean``, as ``numeric::mean``), so the level gate ``rms <= min_rms`` and the lag
range are exact, and ``window_duration_s`` and ``source``. To rounding: the normalized
autocorrelation n_j. The Hann weights differ by < 2**-51 (``test_numeric_parity.py``),
so windowed samples by < 2**-50 |x_i|. The zero-padded spectrum X (length M, a power of
two) differs by at most E = sqrt(2) B(M) ||X||_2 + sqrt(M) 2**-50 ||x||_2, with B(M) the
relative bound of ``fft_bound.fft_difference_bound`` (26.32u per log2 M) over the full
Hermitian spectrum, plus the window term, and ||X||_2 = sqrt(M) ||w||_2. The power
|X_k|**2 then differs by 2 |X_k| |dX_k| + |dX_k|**2 + 6u |X_k|**2 per bin, so every
autocorrelation lag, a 1/M sum over the full spectrum, by dr = (2 ||X|| E + E**2 +
6u ||X||**2) / M plus the inverse transform's own bound on ||r||_2 = ||P||_2 / sqrt(M)
(``pitch_trace.autocorrelation_lag_error``). Dividing by r_0 gives the tolerance
tau = 2 dr / (r_0 - dr) + 2u on each n_j. Where r_0 <= dr the premise fails: either
side's r_0 may take the reference's ``r_0 <= 0`` early return, and the trace counts an
"energy" tie with tau = inf, so every later decision ties too. ``confidence`` is a
clamped n_j and is held to tau.

Each decision and its tie, found on the reference's values (``pitch_trace``). Every
strict comparison whose operands lie within the bound of each other or of the threshold
counts as a tie of its decision, whether or not it could change the result; a tie whose
other verdict could change the result is also "unsettled":

- local maxima (search range "peak set", shorter lags "shorter peak set", prior window
  "prior peak set"): either ``>=`` against a neighbour within 2 tau; unsettled when the
  winner, or a rival within 2 tau of it, is not surely a peak;
- the first-maximum argmax among peaks: a candidate within 2 tau of the best so far;
  unsettled when a sure peak lies within 2 tau of the winner;
- the shorter-lag rejection ``max > max(0.8, n[lag])``: n[lag] within tau of 0.8, or
  the maximum within 2 tau of the threshold (unsettled);
- the prior: its peak's ``< min_confidence`` (tau) and ``>= 0.75 n[lag]`` (2 tau);
- the confidence clamp (n within tau of 0 or 1; the tolerance on ``confidence`` covers
  it) and ``confidence < min_confidence`` (tau; never with a zero threshold);
- the parabolic step's ``|den| > 1e-12``, den = a - 2b + c within 4 tau;
- the pitch range, and the rounding ``round(f0, 2)``: the unrounded f0 within its bound
  of a range end or of a rounding boundary. f0 = rate / (lag + 0.5 (a - c) / den), so
  d_offset <= (tau + 4 tau |offset|) / (|den| - 4 tau) and d_f0 = f0 d_lag / lag_est,
  plus 8u per scalar step.

An unsettled lag decision (and "energy") excludes every field but ``window_duration_s``
and ``source``; an unsettled threshold, denominator or range excludes ``voiced`` and
``f0_hz``; an unsettled rounding lets ``f0_hz`` differ by one step of 0.01. Everything
else must agree exactly (``f0_hz``, ``voiced``, ``prior_override``) or within its bound:
``confidence`` within tau, and on a voiced call the unrounded f0 (the binding's
``estimate_f0_unrounded``) within d_f0 of the trace's, whose ``round(f0, 2)`` is the
reference's published value.

``frame_periodicity_at``: ``np.dot`` goes through BLAS and the port sums sequentially;
each order is within gamma_n sum|terms| of the exact sum (Higham), so the cross term
differs by 2 gamma_n sum|h t| and the norm product by 2 gamma_n + 2u relative; the
tolerance is their effect on the ratio. The analyzer's decision is ``>= 0.25``
(``FRAME_PERIODICITY_VOICED_THRESHOLD``); a value within the tolerance of it is a tie.

``has_lower_octave_spectral_support`` (``rfft`` at the window length, Bluestein for
most): the spectrum differs per bin by E as above with ``fft_difference_bound`` at the
window length; each band power by 2 sqrt(H) E + E**2 + (6u + 2 gamma_b) H; the totals by
their sums plus 2 gamma_8 T; the noise median lies between the medians of P - dP and
P + dP. The totals are the builtin ``sum`` over exact ``float`` band powers, so the
reference's order depends on the Python version: sequential before 3.12, compensated
(Neumaier) from 3.12. Rust sums sequentially. A sequential sum of the 8 powers lies within
gamma_8 T of the exact sum and a compensated one within 2u T, so 2 gamma_8 T covers
either order; on Python 3.13 the two orders differ on 12 of the 36 sums in the analyzer's
18 calls. The trace re-derives the verdict in the reference's order (``1.5 * (rate / n)``)
and the test asserts it equals the reference's. Ties: a spectrum or total power within
its bound of zero, and an interval around the odd fraction (threshold 1e-3) or the
prominence (threshold 20) that contains the threshold; unsettled when a tie can flip the
verdict. Besides the analyzer's calls, every voiced 80 ms window of the 20 ms replay
streams is checked with the reference F0 and its lower octave as candidates.

Measured on macOS arm64 (NumPy 2.4.4):

- ``estimate_f0``: 8,966 calls (3,100 analyzer, 3,024 resonance, 2,842 quality), 2,476
  with a prior, 90 prior overrides, 7,108 voiced. Ties: "peak set" on 14 calls, none
  unsettled, and 0 at every other decision; no tie changed an output, and ``voiced``,
  ``prior_override`` and ``f0_hz`` agree on every call. ``confidence`` differs on 5,174
  calls, by at most 5.6e-16, 0.096% of tau (tau from 2.5e-13 to 3.3e-12). The unrounded
  f0 differs on 2,953 of the 7,108 voiced calls, by at most 1.5e-12 Hz, 0.26% of its
  bound (at most 5.4e-8 Hz). The level gate is exact; the rms closest to its ``min_rms``
  is 2.1% away.
- ``frame_periodicity_at``: 2,105 calls; 1,835 values differ, by at most 5.4e-15, 1.4%
  of the tolerance; 0 ties at 0.25 (1,927 at or above it).
- ``has_lower_octave_spectral_support``: 18 analyzer calls (12 True) and 2,062 probe
  calls (1,444 True); 0 ties, 0 disagreements.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import (
    EstimateCall,
    analyzer_names,
    on_streams,
    recorded_calls,
)
from tests.test_rust_core.foundation_frames import analyzer_windows, twenty_ms_streams
from tests.test_rust_core.pitch_trace import (
    LAG_DECISIONS,
    VOICING_DECISIONS,
    EstimateTrace,
    trace_estimate_f0,
    trace_frame_periodicity,
    trace_lower_octave_support,
)
from tests.test_rust_core.replay import ReplayStream
from vocal_analyzer.realtime import pitch
from vocal_analyzer.realtime.analyzer import PITCH_WINDOW_S


def _assert_estimate_matches(call: EstimateCall) -> None:
    trace, expected, actual = call.trace, call.expected, call.actual
    context = (call.site, call.stream, call.kwargs, expected)
    # The trace's own result, round(trace.f0, 2) included, is the reference's.
    assert trace.result == expected, context
    assert actual.window_duration_s == expected.window_duration_s, context
    assert actual.source == expected.source == "live_preview", context
    if trace.unsettled & set(LAG_DECISIONS):
        return
    assert actual.prior_override == expected.prior_override, context
    assert abs(actual.confidence - expected.confidence) <= trace.tolerance, context
    if trace.unsettled & set(VOICING_DECISIONS):
        return
    assert actual.voiced == expected.voiced, context
    if expected.voiced:
        assert abs(call.unrounded.f0_hz - trace.f0) <= trace.f0_tolerance, context
    if "rounding" in trace.unsettled and expected.f0_hz is not None:
        assert abs(actual.f0_hz - expected.f0_hz) <= 0.01 + 1e-9, context
    else:
        assert actual.f0_hz == expected.f0_hz, context


def test_estimate_f0_matches_every_call_the_analyzer_makes() -> None:
    calls = on_streams(recorded_calls().estimates, analyzer_names())
    sites = Counter(call.site for call in calls)
    assert {"analyzer", "quality", "resonance"} <= set(sites), sites
    assert any(call.kwargs.get("previous_f0_hz") is not None for call in calls)
    assert any(call.expected.prior_override for call in calls)
    for call in calls:
        _assert_estimate_matches(call)


def test_frame_periodicity_matches_every_call_the_analyzer_makes() -> None:
    calls = on_streams(recorded_calls().periodicity, analyzer_names())
    assert calls
    for call in calls:
        assert abs(call.actual - call.trace.value) <= call.trace.tolerance, call.stream
        threshold = pitch.FRAME_PERIODICITY_VOICED_THRESHOLD
        if not call.trace.threshold_tie:
            assert (call.actual >= threshold) == (call.trace.value >= threshold), call.stream


def test_lower_octave_support_matches_every_call_the_analyzer_makes() -> None:
    calls = on_streams(recorded_calls().lower_octave, analyzer_names())
    assert {True, False} <= {call.trace.result for call in calls}
    for call in calls:
        assert call.trace.result == call.trace.reference, call.stream
        if not call.trace.unsettled:
            assert call.actual == call.trace.result, call.stream


@pytest.mark.parametrize("stream", twenty_ms_streams(), ids=lambda stream: stream.name)
def test_lower_octave_support_matches_on_every_voiced_pitch_window(stream: ReplayStream) -> None:
    rate = stream.sample_rate_hz
    for windows in analyzer_windows(stream, (PITCH_WINDOW_S,)):
        window = windows[PITCH_WINDOW_S]
        f0 = pitch.estimate_f0(window, sample_rate_hz=rate).f0_hz
        if f0 is None:
            continue
        for candidate in (f0, f0 / 2):
            trace = trace_lower_octave_support(window, sample_rate_hz=rate, lower_f0_hz=candidate)
            actual = vocal_analyzer_core.has_lower_octave_spectral_support(
                window, sample_rate_hz=rate, lower_f0_hz=candidate
            )
            assert trace.result == trace.reference, (stream.name, candidate)
            if not trace.unsettled:
                assert actual == trace.result, (stream.name, candidate)


def test_the_lower_octave_band_width_follows_the_reference_order() -> None:
    """At 10,624 Hz and 850 samples, 1.5 * (rate / n) keeps lower_f0 = 106.24 Hz's band to
    bins 8-9 and the verdict False; (1.5 * rate) / n rounds up past bins 7 and 10, which
    would make it True."""
    rate, lower_f0_hz = 10_624, 106.24
    t = np.arange(850) / rate
    window = np.asarray(
        0.01583 * np.sin(2 * np.pi * 106.113 * t) + 0.5 * np.sin(4 * np.pi * 106.113 * t),
        dtype=np.float32,
    )
    trace = trace_lower_octave_support(window, sample_rate_hz=rate, lower_f0_hz=lower_f0_hz)
    assert (trace.result, trace.reference, trace.unsettled) == (False, False, False)
    actual = vocal_analyzer_core.has_lower_octave_spectral_support(
        window, sample_rate_hz=rate, lower_f0_hz=lower_f0_hz
    )
    assert actual is False


def _tone(f0_hz: float, partials: tuple[float, ...], length: int = 1280) -> np.ndarray:
    t = np.arange(length) / 16_000
    return np.sum(
        [a * np.sin(2 * np.pi * (k + 1) * f0_hz * t) for k, a in enumerate(partials)], axis=0
    )


EDGE_CASES = [
    (np.zeros(1280), {}),
    (np.array([0.3, -0.2]), {}),
    (np.full(1280, 0.25), {}),
    (_tone(220.0, (0.5,), length=40), {}),
    (_tone(700.0, (0.5,)), {"pitch_ceiling_hz": 300.0}),
    (_tone(110.0, (0.1, 0.6)), {"previous_f0_hz": 110.0}),
    (_tone(110.0, (0.1, 0.6)), {"previous_f0_hz": math.nan}),
    (_tone(110.0, (0.1, 0.6)), {"previous_f0_hz": -110.0}),
    (_tone(150.0, (0.5,)), {"previous_f0_hz": 370.0}),
    (_tone(150.0, (0.5,)), {"min_confidence": 1.0}),
    (_tone(150.0, (0.5,)), {"min_rms": 0.5}),
    (_tone(90.0, (0.5, 0.3, 0.2)), {"pitch_floor_hz": 100.0}),
]


@pytest.mark.parametrize(("samples", "kwargs"), EDGE_CASES)
def test_edge_inputs_match_the_reference(samples: np.ndarray, kwargs: dict[str, float]) -> None:
    arguments = {"sample_rate_hz": 16_000, **kwargs}
    trace = trace_estimate_f0(samples, **arguments)
    assert not trace.unsettled
    _assert_estimate_matches(_edge_call(samples, arguments, trace))


def _edge_call(
    samples: np.ndarray, arguments: dict[str, float], trace: EstimateTrace
) -> EstimateCall:
    expected = pitch.estimate_f0(samples, **arguments)
    actual = vocal_analyzer_core.estimate_f0(samples, **arguments)
    unrounded = vocal_analyzer_core.estimate_f0_unrounded(samples, **arguments)
    return EstimateCall("edge", "edge", arguments, trace, expected, actual, unrounded)


def _endpoints_only(interior: dict[int, float]) -> np.ndarray:
    """Zeros with endpoints 0.5 and -0.5, which the Hann window zeroes."""
    samples = np.zeros(1280, dtype=np.float32)
    samples[0], samples[-1] = 0.5, -0.5
    for index, value in interior.items():
        samples[index] = value
    return samples


@pytest.mark.parametrize(
    "samples",
    [_endpoints_only({}), _endpoints_only({500: 1e-18, 580: -2e-18, 660: 1e-18})],
    ids=["zero energy", "energy below its bound"],
)
def test_energy_within_its_bound_is_a_tie(samples: np.ndarray) -> None:
    """The rms passes the level gate, but the windowed energy (0, or 5.6e-36) is no
    larger than its error bound: tau has no bound, and every decision after it ties."""
    arguments = {"sample_rate_hz": 16_000}
    trace = trace_estimate_f0(samples, **arguments)
    assert "energy" in trace.unsettled
    assert trace.tolerance == math.inf
    _assert_estimate_matches(_edge_call(samples, arguments, trace))


def test_exactly_equal_peaks_take_the_first() -> None:
    """quality.py's call shape (48 kHz, 120 ms, ``min_confidence=0``) on an impulse at
    sample 4096 = M / 4 of the 16,384-point transform, endpoints 0.5 and -0.75 zeroed by
    the window: its power spectrum is constant, so the autocorrelation is exactly 0 at
    every lag in both implementations, and every lag in 80..640 is a local peak of the same
    value. Those exact equalities are peak-set and argmax ties, which the replay comparison
    excludes;
    here the operands are exact on both sides, and the first maximum, lag 80, gives
    48000 / 80 = 600 Hz (the last would give 75 Hz)."""
    samples = np.zeros(5760, dtype=np.float32)
    samples[0], samples[4096], samples[-1] = 0.5, 0.25, -0.75
    arguments = {"sample_rate_hz": 48_000, "min_confidence": 0.0}
    centered = samples.astype(np.float64)
    autocorr = pitch._autocorrelate_nonnegative(centered * np.hanning(len(centered)))
    assert float(np.mean(centered)) == 0.0 and autocorr[0] > 0
    assert not np.any(autocorr[1:])
    trace = trace_estimate_f0(samples, **arguments)
    assert "argmax" in trace.ties and "peak set" in trace.unsettled
    expected = pitch.estimate_f0(samples, **arguments)
    assert (expected.f0_hz, expected.confidence, expected.voiced) == (600.0, 0.0, True)
    actual = vocal_analyzer_core.estimate_f0(samples, **arguments)
    assert (actual.f0_hz, actual.confidence, actual.voiced) == (600.0, 0.0, True)


@pytest.mark.parametrize(
    ("samples", "kwargs", "message"),
    [
        ([0.1, 0.2, 0.3], {"sample_rate_hz": 0}, "sample_rate_hz must be positive"),
        ([0.1, 0.2, 0.3], {"pitch_floor_hz": math.inf}, "pitch_floor_hz must be finite"),
        ([0.1, 0.2, 0.3], {"pitch_ceiling_hz": math.nan}, "pitch_ceiling_hz must be finite"),
        ([0.1, 0.2, 0.3], {"min_confidence": math.nan}, "min_confidence must be finite"),
        ([0.1, 0.2, 0.3], {"min_rms": math.inf}, "min_rms must be finite"),
        ([0.1, 0.2, 0.3], {"pitch_floor_hz": -1.0}, "pitch bounds must be positive"),
        ([0.1], {"pitch_floor_hz": 600.0}, "pitch_floor_hz must be lower than pitch_ceiling_hz"),
        ([0.1], {"min_confidence": -0.1}, "min_confidence must be between 0 and 1"),
        ([0.1], {"min_rms": -1.0}, "min_rms must be non-negative"),
        ([[0.1, 0.2]], {}, "samples must be a mono 1-D array"),
        ([0.1, math.nan], {}, "samples must be finite"),
    ],
)
def test_invalid_arguments_raise_the_reference_errors(
    samples: list[float], kwargs: dict[str, float], message: str
) -> None:
    arguments = {"sample_rate_hz": 16_000, **kwargs}
    for estimate in (pitch.estimate_f0, vocal_analyzer_core.estimate_f0):
        with pytest.raises(ValueError, match=message):
            estimate(np.asarray(samples), **arguments)


def test_frame_periodicity_edge_inputs_match_the_reference() -> None:
    frame = _tone(200.0, (0.5,), length=400)
    for f0_hz in (200.0, 400.0, 30.0, -200.0, math.inf):
        trace = trace_frame_periodicity(frame, sample_rate_hz=16_000, f0_hz=f0_hz)
        actual = vocal_analyzer_core.frame_periodicity_at(frame, sample_rate_hz=16_000, f0_hz=f0_hz)
        assert abs(actual - trace.value) <= trace.tolerance
    for function in (pitch.frame_periodicity_at, vocal_analyzer_core.frame_periodicity_at):
        assert function(np.zeros(400), sample_rate_hz=16_000, f0_hz=200.0) == 0.0
        with pytest.raises(ZeroDivisionError):
            function(frame, sample_rate_hz=16_000, f0_hz=0.0)
        with pytest.raises(ValueError, match="cannot convert float NaN to integer"):
            function(frame, sample_rate_hz=16_000, f0_hz=math.nan)
