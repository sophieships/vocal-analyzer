"""The Rust LPC formant pick reproduces ``realtime/formant_peaks.py`` on every live call.

Inputs (``analyzer_calls.py``): every ``estimate_frame_formants`` call the reference
resonance accumulator makes inside ``StreamingAnalyzer`` over the 40 replay streams with
every live metric enabled, which is every voiced 30 ms frame of the decimated 16 kHz
stream (order-18 fit, ceiling 5,500 Hz, the voicing gate's ``min_rms``, the shipped peak
filter). Each frame goes through the binding's ``_frame_candidates`` and
``estimate_frame_formants`` with the recorded keyword arguments; the reference's
``_frame_candidates`` gives every pole and its verdict.

Exact by construction: the centring and the level gate (pairwise ``np.mean`` on both
sides), the pre-emphasis, the LPC order and so the outcomes ``below_level`` and the
order check. Everything after the window differs at rounding, and
``formant_trace.trace_frame_formants`` carries a bound through each step, to first order
in u = 2**-53:

- Window: the Hamming weights differ by <= 2**-51 (``test_numeric_parity.py``), so each
  windowed sample by dw_i = 2**-51 |e_i| + 2u |w_i|.
- Autocorrelation (``np.correlate``, one BLAS ``ddot`` per lag; a sequential sum here).
  Each order is within gamma_m S_k of the exact lag (Higham; it holds with FMA too),
  S_k = sum |w_{i+k} w_i| over m = n - k terms, and the exact lags differ by
  P_k = sum (|w_{i+k}| dw_i + dw_{i+k} |w_i| + dw_i dw_{i+k}), so
  dr_k = P_k + gamma_m (2 S_k + P_k).
- Levinson-Durbin (the reference's recursion, ported step for step; only its
  ``np.dot`` is BLAS). Each local difference between the two runs has a bound: the dot
  2 gamma_{i-1} sum |a_j r_{i-j}| plus 2u |acc|, each rounded scalar 2u |value|, and
  the inputs dr_k. A componentwise absolute bound compounded step by step overflows on
  strongly predictable frames (it grows like prod (1 + |k_j|) divided by the shrinking
  error), so the trace instead carries every quantity's signed first-order sensitivity
  to each of these sources (forward-mode derivatives on the reference's values) and
  bounds a difference by sum_s |d x / d source_s| b_s. Decisions: ``abs(reflection) >=
  1`` and ``error <= 1e-12`` tie when the value is within its bound of the threshold;
  ``autocorr[0] <= 0`` when r_0 <= dr_0.
- Roots (``np.roots``: LAPACK ``dgeev`` on the companion matrix; EISPACK ``balanc`` +
  ``hqr`` here). A simple root z moves by -sum_j da_j z**(p-j) / p'(z) under the
  coefficients' perturbation, combined over each source's signed sensitivities before
  taking magnitudes. Each eigensolver is backward stable on its balanced matrix B:
  its eigenvalues are exact for B + E with ||E||_F <= p(n) u ||B||_F, p(n) taken as n
  (LAPACK Users' Guide 4.8), so it adds n u ||B||_F kappa_B(z), kappa_B(z) = ||D^-1 x||
  ||D y|| / |p'(z)| with x = (z**(n-1), ..., 1), y the Horner partial sums of the
  polynomial at z, and D the balancing scale: LAPACK's ``dgebal`` (``scipy.linalg.
  matrix_balance``) for the reference, EISPACK's for the port. Two roots whose bounds
  overlap are a "root cluster" tie: which root is which, and whether a near-real pair
  is real, can then change. The coefficients' perturbation dominates each root's bound:
  the port's eigensolver term is at most 17.7% of it on the replay set (median 0.09%).
  An unbalanced port's term, n u ||C||_F kappa_C(z) on the companion matrix C itself, is
  0.39 to 398 times the balanced one there, which would raise no root's bound by more
  than 5%; a port with ``balance`` removed stays within 4.1% of these bounds (measured),
  so this test cannot see the balancing. ``rust/crates/vocal-core/tests/roots.rs`` does:
  roots from 1e-4 to 1e4 lose about seven digits without it.
- Frequency and bandwidth: angle and log|z| move by the imaginary and real parts of
  dz / z, plus the eigensolver term over |z|; then 8u relative for ``atan2`` or ``log``
  (one ulp on each side) and the scalar steps, and 2u on log|z| for ``hypot``. A
  verdict's four comparisons (f against 90 Hz and the ceiling, B against the filter's
  floor and cap) each tie when some point of the box (f +- df) x (B +- dB) evaluates it
  with its operand within its bound of the threshold; the sorted order ties when two
  neighbours' frequency intervals overlap.

Fields: ``outcome`` and the order exact unless a fit or verdict tie; each candidate's
``frequency_hz`` within df and ``bandwidth_hz`` within dB unless a fit tie; ``verdict``
exact unless that candidate's verdict is tied; F1-F3 within the accepted candidates' df.

Measured on macOS arm64 (NumPy 2.4.4, Accelerate): 1,889 calls (1,888 ``formants``,
1 ``too_few_candidates``), 16,035 candidates. 0 ties at every decision (energy,
reflection and error floor at each of the 18 Levinson steps, root cluster, frequency
floor, formant ceiling, bandwidth floor, bandwidth cap, candidate order), so none changed
an output. Frequencies differ on 15,912 candidates, the largest by 4.4% of its bound;
bandwidths on 15,954, the largest by 3.0% (bounds 1.2e-10 to 0.016 Hz in frequency,
3.2e-10 to 0.057 Hz in bandwidth). Every verdict, outcome and order agrees, and F1-F3
are within the same bounds. Linux x86_64 (OpenBLAS) is not measured here; CI runs it.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import on_streams, recorded_calls, replay_names
from tests.test_rust_core.formant_trace import (
    FIT_DECISIONS,
    VERDICT_DECISIONS,
    FormantTrace,
    trace_frame_formants,
)
from vocal_analyzer.realtime import formant_peaks


def _assert_frame_matches(
    frame: np.ndarray, kwargs: dict[str, Any], trace: FormantTrace, context: object
) -> None:
    assert trace.agrees_with_reference(), context
    outcome, order, candidates = vocal_analyzer_core._frame_candidates(frame, **kwargs)
    if any(trace.ties[decision] for decision in FIT_DECISIONS):
        return
    formants = vocal_analyzer_core.estimate_frame_formants(frame, **kwargs)
    expected = formant_peaks.estimate_frame_formants(frame, **kwargs)
    if not any(trace.ties[decision] for decision in VERDICT_DECISIONS):
        assert (outcome, order) == (trace.outcome, trace.order), context
        assert (formants is None) == (expected is None), context
        if expected is not None:
            for actual, value, bound in zip(
                formants, expected, trace.formant_tolerances(), strict=True
            ):
                assert abs(actual - value) <= bound, context
    assert len(candidates) == len(trace.candidates), context
    for index, (actual, reference) in enumerate(zip(candidates, trace.candidates, strict=True)):
        frequency_bound = trace.frequency_tolerances[index]
        bandwidth_bound = trace.bandwidth_tolerances[index]
        assert abs(actual.frequency_hz - reference.frequency_hz) <= frequency_bound, context
        assert abs(actual.bandwidth_hz - reference.bandwidth_hz) <= bandwidth_bound, context
        if not trace.verdict_ties[index]:
            assert actual.verdict == reference.verdict, (context, index)


def test_every_frame_the_accumulator_fits_matches() -> None:
    calls = on_streams(recorded_calls().resonance.formant_calls, replay_names())
    assert len(calls) > 1_000
    assert {call.trace.outcome for call in calls} >= {"formants", "too_few_candidates"}
    assert {call.kwargs["peak_filter"] for call in calls} == {formant_peaks.SHIPPED_PEAK_FILTER}
    for index, call in enumerate(calls):
        _assert_frame_matches(call.frame, call.kwargs, call.trace, (call.stream, index))


def _vowel(rate: int, length: int) -> np.ndarray:
    t = np.arange(length) / rate
    source = sum(np.sin(2 * np.pi * 150 * k * t) / k for k in range(1, 30))
    signal = np.asarray(source, dtype=np.float64)
    for frequency, bandwidth in ((600.0, 120.0), (1_500.0, 150.0), (2_600.0, 200.0)):
        radius = math.exp(-math.pi * bandwidth / rate)
        a1, a2 = 2 * radius * math.cos(2 * math.pi * frequency / rate), -radius * radius
        out = np.zeros_like(signal)
        for i in range(len(signal)):
            out[i] = (
                signal[i] + a1 * (out[i - 1] if i else 0.0) + a2 * (out[i - 2] if i > 1 else 0.0)
            )
        signal = out
    return 0.5 * signal / np.max(np.abs(signal))


EDGE_CASES = [
    ("silence", np.zeros(480), {}),
    ("constant", np.full(480, 0.25), {}),
    ("one sample", np.array([0.3]), {}),
    ("order two", np.array([0.5, -0.5, 0.4, -0.3, 0.2, 0.1]), {}),
    ("order three", np.array([0.5, -0.5, 0.4, -0.3, 0.2, 0.1, -0.2, 0.3]), {}),
    ("vowel", _vowel(16_000, 480), {}),
    ("vowel, low ceiling", _vowel(16_000, 480), {"formant_ceiling_hz": 1_000.0}),
    ("vowel, loud gate", _vowel(16_000, 480), {"min_rms": 0.9}),
    (
        "vowel, narrow filter",
        _vowel(16_000, 480),
        {"peak_filter": formant_peaks.NARROW_PEAK_FILTER},
    ),
    ("vowel at 8 kHz", _vowel(8_000, 240), {"sample_rate_hz": 8_000}),
    ("vowel at 48 kHz, order 50", _vowel(48_000, 1_440), {"sample_rate_hz": 48_000}),
    ("noise", np.random.default_rng(7).normal(0.0, 0.1, 480), {}),
    ("not finite", np.where(np.arange(480) == 10, np.nan, _vowel(16_000, 480)), {}),
]


@pytest.mark.parametrize(("name", "frame", "overrides"), EDGE_CASES, ids=[c[0] for c in EDGE_CASES])
def test_edge_frames_match_the_reference(
    name: str, frame: np.ndarray, overrides: dict[str, Any]
) -> None:
    kwargs: dict[str, Any] = {
        "sample_rate_hz": 16_000,
        "formant_ceiling_hz": 5_500.0,
        "min_rms": 1e-4,
        "peak_filter": formant_peaks.SHIPPED_PEAK_FILTER,
    }
    kwargs.update(overrides)
    with np.errstate(invalid="ignore"):
        trace = trace_frame_formants(frame, **kwargs)
        assert not +trace.ties, (name, trace.ties)
        _assert_frame_matches(frame, kwargs, trace, name)


def test_the_edge_cases_reach_every_outcome() -> None:
    outcomes = {
        formant_peaks._frame_candidates(
            frame,
            sample_rate_hz=16_000,
            formant_ceiling_hz=overrides.get("formant_ceiling_hz", 5_500.0),
            min_rms=overrides.get("min_rms", 1e-4),
            peak_filter=formant_peaks.SHIPPED_PEAK_FILTER,
        )[0]
        for _name, frame, overrides in EDGE_CASES
        if "sample_rate_hz" not in overrides
    }
    assert outcomes == {"below_level", "lpc_failed", "formants", "too_few_candidates"}


def test_a_non_mono_frame_is_rejected() -> None:
    with pytest.raises(ValueError, match="samples must be a mono 1-D array"):
        vocal_analyzer_core.estimate_frame_formants(
            np.zeros((2, 480)), sample_rate_hz=16_000, formant_ceiling_hz=5_500.0
        )
