"""The Rust live-quality estimate reproduces ``realtime/quality.py`` on every analyzer call.

Inputs (``analyzer_calls.py``): every ``estimate_live_quality`` call the reference
``StreamingAnalyzer`` makes over the 40 replay streams, the 8 octave-scenario streams and
the 2 full-length jfk.wav streams, each repeated through the binding.

Exact by construction: the warming-up test (one integer division), the centring and the
mean square (pairwise ``np.mean``), so the level gate ``rms <= 1e-4``, and the reason
codes. To rounding:

- ``periodicity`` is ``estimate_f0``'s confidence with ``min_confidence=0`` on the
  centred window, held to that call's tau from ``pitch_trace`` (derived in
  ``test_pitch_parity.py``). A tie on one of its lag decisions could change the
  confidence by more than tau and excludes every field.
- ``brightness``: the Hann-windowed spectrum differs by E per bin (the FFT bound of
  ``test_fft_parity.py`` on the window length, plus 2**-50 ||x|| sqrt(n) for the window),
  so each power by e_k = 2 |X_k| E + E**2 + 6u P_k. Both band sums run in the same
  pairwise order over the same bins: each differs by sum(e) + 2 gamma_n sum(P). The ratio
  N / T then differs by (dN + b dT) / (T - dT) + 2u b.
- ``spectral_slope_db_per_octave``: y_k = 10 log10 P_k differs by
  (10 / ln 10) e_k / (P_k - e_k) plus two ulps of each log, x_k = log2 f_k by two ulps.
  The least-squares slope s = sum((x - xbar)(y - ybar)) / Sxx moves by
  sum(|x_k - xbar| dy_k) / Sxx from y and sum(|y_k - ybar - 2 s (x_k - xbar)| dx_k) / Sxx
  from x, and the two solvers (SVD in NumPy, the closed form here) by
  ``test_numeric_parity._polyfit_bounds``.

Each bound gets a factor 1 + 1e-6 for the second-order terms; a bound whose premise
fails (T no larger than its bound, a bin within its bound of zero) is infinite.

Decisions and their ties (``quality_trace``, which derives the estimate, its spectral
proxies included, in the reference's order and asserts both equal the reference's on
every call; ties are counted per comparison): the level gate
``rms <= 1e-4`` (exact, so a tie only at equality); the lag decisions inside
``estimate_f0``; ``periodicity < 0.25`` (low_snr) and ``>= 0.60`` (the confidence label)
within tau; each bin above 80 Hz within its bound of zero (``power > 0``, the valid-bin
mask); ``total_power <= 0`` with T within its bound of zero (total power). The three
fields are published as ``round(x, 3)`` of a Python float (``python_round``); a value
within its bound of a rounding boundary is a rounding tie and may differ by one step of
0.001. A lag or floor tie excludes every field but the warming-up and level gates; a
label tie excludes ``confidence``; a valid-bin or total-power tie excludes brightness
and the slope from the unrounded comparison and the slope from the published one. Rust's
values
before rounding (``estimate_live_quality_unrounded``, which ``estimate_live_quality``
rounds in one place) are held to the same bounds and, away from rounding ties, round to
the reference's published values; ``estimate_f0``'s confidence on the centred window,
the operand of the periodicity decisions, is held to tau on every call that reaches it.

Measured on macOS arm64 (NumPy 2.4.4) over 4,192 calls (2,311 moderate, 1,031 low, 850
unavailable: 170 warming up, 86 insufficient signal, 594 low SNR):

- Ties: 0 level-gate (every rms is 0 or at least 1.3e-3), 0 lag, 0 floor, 0 label, 0
  total-power, 0 periodicity or brightness rounding; 194 valid-bin comparisons in 141
  calls (at most 12 in one call; 0 changed an output); 970 slope rounding, one per call,
  in 970 of the 3,342 published slopes (1 changed the published slope).
- The slope rounding ties are many because the FFT bound is normwise: E is the same for
  every bin, so a low-power bin's dB value gets a bound (10 / ln 10) e_k / (P_k - e_k)
  far above its actual difference. 546 of the 3,201 slope bounds outside valid-bin ties
  are at least 5e-4, half a rounding step, so those calls tie whatever the value; the
  measured slope differences stay below 0.0061% of their bounds.
- ``periodicity``: published values all equal; ``estimate_f0``'s confidence differs on
  2,333 of 3,936 calls, by at most 5.6e-16 (0.039% of its tau; tau from 3.3e-13 to
  3.3e-12); the unrounded estimate's differs on 2,048 of 3,342.
- ``brightness``: published values all equal; unrounded differs on 2,531 of 3,201 calls
  outside valid-bin ties, by at most 3.3e-16 (0.010% of its bound; bounds from 2.5e-19 to
  1.7e-11).
- ``spectral_slope_db_per_octave``: unrounded differs on 3,194 of 3,201 calls outside
  valid-bin ties, by at most 3.8e-7 dB per octave (0.0061% of its bound; bounds from
  1.4e-9 to 0.77, the large ones where a bin's power is near its bound). One published
  value differs by one step, on ``sine-220-48000-awkward``: the reference's unrounded
  slope is -16.93449999389941, 6.1e-9 from the boundary, inside its bound of 0.016.
"""

from __future__ import annotations

from collections import Counter

import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import QualityCall, recorded_calls
from tests.test_rust_core.quality_trace import SPECTRAL_TIES
from vocal_analyzer.realtime import quality

FIELDS = ("periodicity", "brightness", "spectral_slope_db_per_octave")
ROUNDING_TIES = {
    "periodicity": "periodicity rounding",
    "brightness": "brightness rounding",
    "spectral_slope_db_per_octave": "slope rounding",
}


def _assert_call_matches(call: QualityCall) -> None:
    trace, actual = call.trace, call.actual
    expected = trace.result
    context = (call.stream, expected, trace.ties)
    spectral_tie = trace.tied(*SPECTRAL_TIES)
    if trace.periodicity is not None and expected.periodicity is not None:
        # The trace reaches the reference's own values.
        assert round(trace.periodicity, 3) == expected.periodicity, context
        assert trace.brightness is not None and trace.slope is not None
        assert round(trace.brightness, 3) == expected.brightness, context
        assert round(trace.slope, 3) == expected.spectral_slope_db_per_octave, context
    if trace.tied("pitch lag", "periodicity floor"):
        return
    if not trace.tied("confidence label"):
        assert actual.confidence == expected.confidence, context
    assert actual.reasons == expected.reasons, context
    for name in FIELDS:
        value, reference = getattr(actual, name), getattr(expected, name)
        if name == "spectral_slope_db_per_octave" and spectral_tie:
            continue
        if reference is None or not trace.tied(ROUNDING_TIES[name]):
            assert value == reference, (name, *context)
        else:
            assert abs(value - reference) <= 0.001 + 1e-12, (name, *context)


def test_live_quality_matches_every_call_the_analyzer_makes() -> None:
    calls = recorded_calls().quality
    outcomes = Counter(call.trace.result.confidence for call in calls)
    reasons = Counter(call.trace.result.reasons[0] for call in calls)
    assert {"moderate", "low", "unavailable"} <= set(outcomes), outcomes
    assert {"warming_up", "insufficient_signal", "low_snr"} <= set(reasons), reasons
    for call in calls:
        _assert_call_matches(call)


def test_unrounded_values_are_within_their_bounds() -> None:
    """Rust's values before rounding, from ``estimate_live_quality_unrounded``, lie within
    their bounds of the reference's and round to its published values away from ties."""
    compared = published = 0
    for call in recorded_calls().quality:
        trace, unrounded, expected = call.trace, call.unrounded, call.trace.result
        if trace.periodicity is None or trace.tied("pitch lag", "periodicity floor"):
            continue
        compared += 1
        assert call.periodicity is not None
        assert abs(call.periodicity - trace.periodicity) <= trace.periodicity_tolerance
        if expected.periodicity is None:
            assert unrounded.periodicity is None, call.stream
            continue
        published += 1
        operands = {
            "periodicity": (trace.periodicity, trace.periodicity_tolerance),
            "brightness": (trace.brightness, trace.brightness_tolerance),
            "spectral_slope_db_per_octave": (trace.slope, trace.slope_tolerance),
        }
        for name, (reference, tolerance) in operands.items():
            if name != "periodicity" and trace.tied(*SPECTRAL_TIES):
                continue
            value = getattr(unrounded, name)
            assert reference is not None and value is not None, (name, call.stream)
            assert abs(value - reference) <= tolerance, (name, call.stream)
            if not trace.tied(ROUNDING_TIES[name]):
                assert round(value, 3) == getattr(expected, name), (name, call.stream)
    assert compared > 3000
    assert published > 3000


def test_bounds_hold_where_the_rounded_value_differs() -> None:
    """A published value that differs by a step is a rounding tie, never a port error."""
    for call in recorded_calls().quality:
        for name in FIELDS:
            value, reference = getattr(call.actual, name), getattr(call.trace.result, name)
            if value is not None and reference is not None and value != reference:
                assert call.trace.tied(ROUNDING_TIES[name], *SPECTRAL_TIES), (call.stream, name)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sample_rate_hz": 0}, "sample_rate_hz must be positive"),
        ({"sample_rate_hz": 16_000, "min_window_s": 0.0}, "min_window_s must be finite"),
        ({"sample_rate_hz": 16_000, "periodicity_floor": 1.5}, "periodicity_floor must be"),
    ],
)
def test_invalid_arguments_raise_the_reference_errors(
    kwargs: dict[str, float], message: str
) -> None:
    for estimate in (quality.estimate_live_quality, vocal_analyzer_core.estimate_live_quality):
        with pytest.raises(ValueError, match=message):
            estimate([0.1, 0.2, 0.3], **kwargs)
        with pytest.raises(ValueError, match="samples must be"):
            estimate([[0.1], [0.2]], sample_rate_hz=16_000)
        with pytest.raises(ValueError, match="samples must be finite"):
            estimate([0.1, float("nan")], sample_rate_hz=16_000)
