"""The Rust resonance accumulator reproduces ``realtime/resonance.py`` on the analyzer's calls.

Inputs (``analyzer_calls.py``): the reference ``StreamingAnalyzer`` over the 40 replay
streams with every live metric enabled logs its accumulator's constructor arguments and
every ``add_samples`` (the decimated 16 kHz hop, the voicing gate's ``min_rms``) and
``metrics`` call. Each log is replayed into a fresh binding
``StreamingResonanceAccumulator``, and after every call its state and result are
compared.

Exact by construction: the frame grid, the ring buffer reads, the expiry trim (the
timestamps are the same float operations, part A's ring buffer and scheduler), so
``frame_count`` is compared after every ``add_samples``; the reason codes; the
``warming_up`` and ``min_voiced_frames`` decisions once the rows agree.

Each row's decisions and values come from the frame it was fitted on:

- The voiced-frame gate ``not voiced or confidence < 0.30``: ``voiced`` is B1's decision
  (``pitch_trace``), and the second comparison has the same operand, threshold and tau
  as its "confidence threshold". A frame with an unsettled lag or voicing decision of
  B1's is a "row voicing" tie.
- The LPC pick: a frame with a fit or verdict tie (``formant_trace``) is a "row formants"
  tie. Otherwise each row's F1-F3 is held, unrounded, to the accepted candidates'
  frequency bounds (``test_formant_peaks_parity.py``); the binding's ``_voiced_rows``
  exposes the Rust rows.

A metrics call whose window holds a tied row may differ in every field and is only
counted. Elsewhere:

- Medians (``np.median`` along axis 0 against ``numeric::median``, both a sort and the
  mean of the middle pair): a median of values each within b_i moves by at most max b_i,
  so median k is held to m_k = max over the window's rows of row k's bound, unrounded
  (``metrics_unrounded``, the values ``metrics`` rounds).
- ``90 < f1 < f2 < f3 < ceiling``: an "ordering" tie when an operand is within m_k of
  the threshold or two medians within m_j + m_k of each other.
- Dispersion: the slope is (f3 - f1) / 2 in exact arithmetic, so the medians move it by
  (m_1 + m_3) / 2, plus the two least-squares solvers' difference on the same input
  (``test_numeric_parity._polyfit_bounds``); compared unrounded, as
  ``metrics_unrounded`` returns it.
- ``round(x, 1)`` on every published value: a "rounding" tie when x - b and x + b round
  differently; the published values then may differ by one step of 0.1. Everywhere else
  they are equal, and rounding Rust's unrounded value gives the reference's.

Measured on macOS arm64 (NumPy 2.4.4): 40 accumulators, 2,804 rows (1,889 fitted),
2,864 metrics calls (2,302 ``low``, 502 ``insufficient_voiced_frames``, 60
``warming_up``; ``insufficient_signal`` occurs neither on the replay set nor in the edge
cases here, and ``rust/crates/vocal-core/tests/resonance.rs`` covers it). 0 ties at
every decision (row voicing, row formants, ordering, rounding), so none changed an
output; ``frame_count`` and every published field agree exactly. Unrounded, row values
differ by at most 3.7% of their bounds; the medians differ on all 2,302 estimates, by at
most 0.36% of their bounds; the dispersion on 2,298, by at most 0.26%.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from itertools import pairwise
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.accumulator_calls import AccumulatorLog, ResonanceRecording
from tests.test_rust_core.analyzer_calls import on_streams, recorded_calls, replay_names
from tests.test_rust_core.formant_trace import FIT_DECISIONS, VERDICT_DECISIONS
from tests.test_rust_core.foundation_frames import decimated, twenty_ms_streams
from tests.test_rust_core.pitch_trace import LAG_DECISIONS, VOICING_DECISIONS
from tests.test_rust_core.test_numeric_parity import _polyfit_bounds
from vocal_analyzer.realtime import formant_peaks, resonance

PUBLISHED = ("f1_median_hz", "f2_median_hz", "f3_median_hz", "formant_dispersion_hz")


def _row_ties(recording: ResonanceRecording, window: tuple[int, ...]) -> set[str]:
    ties = set()
    for row_id in window:
        row = recording.rows[row_id]
        if row.pitch_unsettled & {*LAG_DECISIONS, *VOICING_DECISIONS}:
            ties.add("row voicing")
        if row.formant_call is not None:
            trace = recording.formant_calls[row.formant_call].trace
            if any(trace.ties[decision] for decision in (*FIT_DECISIONS, *VERDICT_DECISIONS)):
                ties.add("row formants")
    return ties


def _rounding_tie(value: float, bound: float) -> bool:
    return round(value - bound, 1) != round(value + bound, 1)


def _compare_metrics(
    recording: ResonanceRecording,
    accumulator: vocal_analyzer_core.StreamingResonanceAccumulator,
    expected: resonance.RealtimeResonanceEstimate,
    window: tuple[int, ...],
    ties: Counter[str],
) -> None:
    actual = accumulator.metrics()
    row_ties = _row_ties(recording, window)
    if row_ties:
        ties.update(row_ties)
        return
    rows = [recording.rows[i] for i in window if recording.rows[i].result is not None]
    rust_rows = accumulator._voiced_rows()
    assert len(rust_rows) == len(rows)
    bounds = np.zeros((len(rows), 3))
    for index, (row, rust_row) in enumerate(zip(rows, rust_rows, strict=True)):
        bounds[index] = recording.formant_calls[row.formant_call].trace.formant_tolerances()
        assert np.all(np.abs(np.subtract(rust_row, row.result)) <= bounds[index]), row
    tied_fields: set[str] = set()
    unrounded = accumulator.metrics_unrounded()
    if len(rows) >= 3:
        medians = np.median(np.asarray([row.result for row in rows]), axis=0)
        median_bounds = bounds.max(axis=0)
        operands = [90.0, *medians, 5_500.0]
        operand_bounds = [0.0, *median_bounds, 0.0]
        for (low, d_low), (high, d_high) in pairwise(zip(operands, operand_bounds, strict=True)):
            if high - low <= d_low + d_high:
                ties["ordering"] += 1
                return
        if expected.f1_median_hz is not None:
            f1, f2, f3 = (float(v) for v in medians)
            dispersion = resonance._formant_dispersion(f1, f2, f3)
            dispersion_bound = (median_bounds[0] + median_bounds[2]) / 2 + _polyfit_bounds(
                np.array([1.0, 2.0, 3.0]), medians
            )[0]
            for name, value, bound in zip(
                PUBLISHED, (f1, f2, f3, dispersion), (*median_bounds, dispersion_bound), strict=True
            ):
                assert round(value, 1) == getattr(expected, name), name
                operand = getattr(unrounded, name)
                assert abs(operand - value) <= bound, name
                if _rounding_tie(value, bound):
                    ties["rounding"] += 1
                    tied_fields.add(name)
                else:
                    assert round(operand, 1) == getattr(expected, name), name
    if expected.f1_median_hz is None:
        assert unrounded.to_dict() == expected.to_dict()
    expected_dict, actual_dict = expected.to_dict(), actual.to_dict()
    for name in tied_fields:
        assert abs(actual_dict.pop(name) - expected_dict.pop(name)) <= 0.1 + 1e-9
    assert actual_dict == expected_dict


def _replay(recording: ResonanceRecording, log: AccumulatorLog, ties: Counter[str]) -> None:
    accumulator = vocal_analyzer_core.StreamingResonanceAccumulator(**log.kwargs)
    for event in log.events:
        if event[0] == "add":
            _kind, samples, min_rms, frame_count = event
            accumulator.add_samples(samples, min_rms=min_rms)
            assert accumulator.frame_count == frame_count, log.stream
        else:
            _kind, expected, window = event
            _compare_metrics(recording, accumulator, expected, window, ties)


def test_every_accumulator_call_the_analyzer_makes_matches() -> None:
    recording = recorded_calls().resonance
    logs = on_streams(recording.accumulators, replay_names())
    assert len(logs) == 40
    labels = Counter(
        (event[1].confidence, event[1].reasons)
        for log in logs
        for event in log.events
        if event[0] == "metrics"
    )
    assert labels.keys() >= {
        ("low", ("experimental", "trailing_window")),
        ("unavailable", ("insufficient_voiced_frames",)),
        ("unavailable", ("warming_up",)),
    }
    ties: Counter[str] = Counter()
    for log in logs:
        _replay(recording, log, ties)


def _streams() -> list:
    return [stream for stream in twenty_ms_streams() if stream.sample_rate_hz == 48_000]


def _chunks(name: str) -> Iterator[np.ndarray]:
    stream = next(stream for stream in _streams() if stream.name == name)
    samples = decimated(stream).samples
    # Odd sizes, an empty chunk and a 2-D chunk, which add_samples flattens.
    yield samples[:7]
    yield samples[7:7]
    yield samples[7:1_007].reshape(10, 100)
    for start in range(1_007, len(samples), 333):
        yield samples[start : start + 333]


CONFIGS = [
    {"window_duration_s": 0.1},
    {"min_voiced_frames": 1},
    {"formant_ceiling_hz": 3_000.0},
    {"window_duration_s": 1.5, "min_voiced_frames": 10},
    {"peak_filter": formant_peaks.NARROW_PEAK_FILTER},
]


@pytest.mark.parametrize("config", CONFIGS, ids=[str(c) for c in CONFIGS])
@pytest.mark.parametrize("name", ["vowel-180-48000-20ms", "alternating-48000-20ms"])
def test_other_settings_and_chunkings_match(config: dict[str, Any], name: str) -> None:
    reference = resonance.StreamingResonanceAccumulator(sample_rate_hz=16_000, **config)
    port = vocal_analyzer_core.StreamingResonanceAccumulator(sample_rate_hz=16_000, **config)
    for chunk in _chunks(name):
        reference.add_samples(chunk, min_rms=2e-3)
        port.add_samples(chunk, min_rms=2e-3)
        assert port.frame_count == reference.frame_count
        assert port.metrics().to_dict() == reference.metrics().to_dict()


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sample_rate_hz": 0}, "sample_rate_hz must be positive"),
        ({"window_duration_s": float("nan")}, "window_duration_s must be finite and positive"),
        ({"formant_ceiling_hz": 0.0}, "formant_ceiling_hz must be finite and positive"),
        ({"min_voiced_frames": 0}, "min_voiced_frames must be a positive integer"),
    ],
)
def test_invalid_settings_raise_the_reference_errors(
    kwargs: dict[str, float], message: str
) -> None:
    arguments = {"sample_rate_hz": 16_000, **kwargs}
    for accumulator in (
        resonance.StreamingResonanceAccumulator,
        vocal_analyzer_core.StreamingResonanceAccumulator,
    ):
        with pytest.raises(ValueError, match=message):
            accumulator(**arguments)


def test_invalid_samples_raise_the_reference_errors() -> None:
    for accumulator in (
        resonance.StreamingResonanceAccumulator(sample_rate_hz=16_000),
        vocal_analyzer_core.StreamingResonanceAccumulator(sample_rate_hz=16_000),
    ):
        with pytest.raises(ValueError, match="min_rms must be finite and non-negative"):
            accumulator.add_samples(np.zeros(320), min_rms=-1.0)
        with pytest.raises(ValueError, match="samples must be finite"):
            accumulator.add_samples(np.array([0.0, np.nan]))


def test_the_estimator_id_is_unchanged() -> None:
    assert vocal_analyzer_core.LIVE_RESONANCE_ESTIMATOR == resonance.LIVE_RESONANCE_ESTIMATOR
    assert vocal_analyzer_core.LIVE_RESONANCE_ESTIMATOR == "live_lpc_f1_f3_v1"
