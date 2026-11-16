"""The Rust sibilant frame decisions reproduce ``engine/sibilants.py``, which saved analysis runs.

The live accumulator builds each frame's spectral view, decides whether it is a sibilant
candidate and groups candidates into segments with ports of the engine's
``build_sibilant_frame_view``, ``decide_sibilant_candidate_frame`` and
``form_sibilant_segments``. These tests hold the binding's ports to the engine's
functions:

- on every 25 ms frame ending at a 20 ms hop of the 20 ms replay streams (the frames the
  analyzer cuts), decided against the frame's own high-band power as the trailing peak;
- on the segments those candidates form, per stream;
- on constructed inputs: the candidate frame's constructor, each segment rule with its
  input exactly at the limit, the decision's ``voiced_times`` keyword, and frames too
  short or flat for a spectrum.

Exact by construction: frame times (one division and two additions in the engine's
order), the zero-crossing rate (a count over the same signs), the bin frequencies, and
so the gap (``<= 0.010 + 1e-9``) and duration (``< 0.040``) rules of
``form_sibilant_segments``. To rounding, with u = 2**-53:

- Frame view: the Hamming-windowed spectrum differs by E per bin (``fft_bound`` on the
  frame length, plus 2**-50 sqrt(n) ||x|| for the window), so each power by
  e_k = 2 |X_k| E + E**2 + 6u P_k; a band power, a pairwise sum in the same order over
  the same bins, by sum(e) + 2 gamma_n sum(P) (``sibilant_trace``).
- ``high_band_ratio`` h / T: (dh + r dT) / (T - dT) + 2u r.
- ``high_band_db_relative`` 10 log10(h / peak): (10 / ln 10) rho (1 + rho) with
  rho = dh / (h - dh) + dpeak / (peak - dpeak), plus two ulps of log10 and the scalar
  steps.
- Moments over the 1-8 kHz bins (P, e, f; T = sum P): first-order sensitivities to each
  e_k plus each sum's rounding (2 gamma_n): d cog = (sum |f - c| e + 2 gamma_n (sum fP +
  c T)) / (T - dT); d var from sum |(f - c)**2 - var| e and d cog; d spread =
  d var / (2 spread); skewness S and kurtosis K from sum |z**3 - S| e and
  sum |z**4 - K| e over T - dT, their derivatives in the centre (3 / spread, 4 S /
  spread) and the spread (3 S / spread, 4 K / spread), and two ulps of each ``pow``.
- Flatness exp(mean log P) / mean P: d log P_k = e_k / (P_k - e_k) plus two ulps of
  ``log``; the mean's, ``exp``'s and the arithmetic mean's relative errors add.

Each bound gets a factor 1 + 1e-6 for the second-order terms. A bound whose premise fails
(a denominator no larger than its own bound: T, h, the peak, the mean power, a bin's
power under its log) is infinite, which makes the decisions that use it ties; so is the
flatness bound where the mean log bound passes the float range of ``exp``.

Decisions and their ties (``sibilant_trace``, which derives each verdict and each
segment list in the engine's order and asserts them equal to the engine's): the view's
band powers against zero; the moments being defined (T and the variance against their
bounds); ``high_band_ratio < 0.5``, ``flatness > 0.45`` and ``high_band_db_relative <
-50`` within their bounds; each moment-band bin within its bound of zero, a tied
``bin <= 0`` in ``_band_flatness``, which makes the flatness a tie; the zero-crossing
threshold, the gap and the duration rule, exact, so tied only at equality; and
``median(cog) < 4500`` within the largest cog bound of the group. A verdict tie excludes
that frame, and a stream with one is left out of the segment comparison.
"""

from __future__ import annotations

import dataclasses
from collections import Counter
from functools import cache
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.replay import ReplayStream, replay_streams
from tests.test_rust_core.sibilant_trace import (
    MOMENTS,
    DecisionTrace,
    trace_decision,
    trace_segments,
    trace_view,
)
from vocal_analyzer.engine import sibilants as engine

CANDIDATE_FIELDS = (*MOMENTS, "high_band_ratio", "high_band_db_relative", "zero_crossing_rate")
EXACT_FIELDS = ("start_time", "end_time", "center_time", "zero_crossing_rate")
# The analyzer's sibilant frame and hop.
FRAME_S, HOP_S = 0.025, 0.020
# A rate and frame length whose frame duration, 0.25 s, and frame times are exact.
EXACT_RATE, EXACT_FRAME = 16_384, 4_096


@dataclasses.dataclass
class FrameResult:
    stream: str
    decision: DecisionTrace | None
    expected: engine.SibilantCandidateFrame | None
    actual: Any


def _frames(stream: ReplayStream) -> list[tuple[np.ndarray, float]]:
    """Each full 25 ms frame ending at a 20 ms hop, with its start time."""
    rate = stream.sample_rate_hz
    frame, hop = round(FRAME_S * rate), round(HOP_S * rate)
    samples = np.asarray(stream.samples, dtype=np.float64)
    return [
        (samples[end - frame : end], (end - frame) / rate)
        for end in range(hop, len(samples) + 1, hop)
        if end >= frame
    ]


def _assert_candidate_matches(decision: DecisionTrace, expected: Any, actual: Any) -> None:
    assert (actual is None) == (expected is None), (expected, actual)
    if expected is None:
        return
    for name in EXACT_FIELDS:
        assert getattr(actual, name) == getattr(expected, name), name
    for name in CANDIDATE_FIELDS:
        difference = abs(getattr(actual, name) - getattr(expected, name))
        assert difference <= decision.tolerances[name], name


def _decide(stream: ReplayStream) -> list[FrameResult]:
    rate = float(stream.sample_rate_hz)
    results = []
    for frame, start_time_s in _frames(stream):
        trace = trace_view(frame, rate, start_time_s)
        view = vocal_analyzer_core.build_sibilant_frame_view(frame, rate, start_time_s=start_time_s)
        assert (view is None) == (trace.view is None) or trace.tied, stream.name
        if trace.view is None or view is None or trace.tied:
            results.append(FrameResult(stream.name, None, None, None))
            continue
        assert trace.bin_error is not None
        assert np.array_equal(view.freqs, trace.view.freqs), stream.name
        assert view.zero_crossing_rate == trace.view.zero_crossing_rate, stream.name
        assert np.all(np.abs(view.power - trace.view.power) <= trace.bin_error), stream.name
        assert abs(view.high_power - trace.view.high_power) <= trace.high_tolerance
        assert abs(view.total_power - trace.view.total_power) <= trace.total_tolerance
        peak = trace.view.high_power
        decision = trace_decision(trace, peak, trace.high_tolerance)
        expected = engine.decide_sibilant_candidate_frame(
            trace.view, peak_high_power=peak, voiced_times=np.array([])
        )
        actual = vocal_analyzer_core.decide_sibilant_candidate_frame(
            view, peak_high_power=peak, voiced_times=np.array([])
        )
        results.append(FrameResult(stream.name, decision, expected, actual))
    return results


@cache
def results() -> dict[str, list[FrameResult]]:
    streams = [stream for stream in replay_streams() if stream.name.endswith("-20ms")]
    return {stream.name: _decide(stream) for stream in streams}


def test_views_and_verdicts_match_on_every_replay_frame() -> None:
    frames = [result for stream in results().values() for result in stream]
    decided = [result for result in frames if result.decision is not None]
    assert len(decided) > 1000
    candidates = Counter(result.stream.split("-")[0] for result in decided if result.expected)
    # Synthetic frication, the alternating signal and recorded /s/ all reach a candidate.
    assert {"fricative", "alternating", "cmu"} <= set(candidates), candidates
    for result in decided:
        assert result.decision is not None
        if not result.decision.verdict_tie:
            _assert_candidate_matches(result.decision, result.expected, result.actual)


def test_segments_match_on_each_stream_s_candidates() -> None:
    compared = 0
    for name, stream in results().items():
        decided = [result for result in stream if result.decision is not None]
        if any(result.decision.verdict_tie for result in decided if result.decision):
            continue
        pairs = [
            (result.expected, result.decision.tolerances["center_of_gravity_hz"])
            for result in decided
            if result.expected is not None and result.decision is not None
        ]
        if not pairs:
            continue
        trace = trace_segments(pairs)
        if any(trace.ties.values()):
            continue
        actual = vocal_analyzer_core.form_sibilant_segments(
            [result.actual for result in decided if result.actual is not None]
        )
        compared += len(trace.segments)
        assert [(s.start_time, s.end_time, s.duration, len(s.frames)) for s in actual] == [
            (s.start_time, s.end_time, s.duration, len(s.frames)) for s in trace.segments
        ], name
    assert compared > 0


def _fricative_frame(scale: float) -> np.ndarray:
    """Four tones between 5 and 6.7 kHz: a peaky high band that passes every threshold."""
    t = np.arange(EXACT_FRAME) / EXACT_RATE
    tones = ((5000, 0.3), (5600, 1.1), (6100, 2.0), (6700, 0.7))
    return scale * sum(0.1 * np.sin(2 * np.pi * f * t + phase) for f, phase in tones)


def test_candidate_frame_takes_each_field_where_the_engine_does() -> None:
    """Ten distinct values, positional and by keyword: every field reads back as the
    engine dataclass's does."""
    values = (0.5, 0.525, 0.5125, 6_100.0, 640.0, -0.25, 2.75, 0.875, -3.5, 9_200.0)
    names = [field.name for field in dataclasses.fields(engine.SibilantCandidateFrame)]
    expected = engine.SibilantCandidateFrame(*values)
    for actual in (
        vocal_analyzer_core.SibilantCandidateFrame(*values),
        vocal_analyzer_core.SibilantCandidateFrame(**dict(zip(names, values, strict=True))),
    ):
        assert [getattr(actual, name) for name in names] == [
            getattr(expected, name) for name in names
        ]


def _candidate(start: float, end: float, cog: float = 6000.0) -> tuple[Any, Any]:
    fields = (start, end, (start + end) / 2, cog, 600.0, 0.0, 1.7, 0.99, 0.0, 11_000.0)
    return engine.SibilantCandidateFrame(*fields), vocal_analyzer_core.SibilantCandidateFrame(
        *fields
    )


# A frame ending at 2**-8 s: the next start, that end plus the gap limit, and the gap
# back from it are exact, so the gap equals ``MAX_SEGMENT_GAP_S + 1e-9``.
GAP_END = 2.0**-8
GAP_START = GAP_END + engine.MAX_SEGMENT_GAP_S + 1e-9
SEGMENT_LIMITS = {
    "gap at its limit": [(0.0, GAP_END), (GAP_START, GAP_START + 0.03)],
    "duration at its limit": [(0.0, engine.MIN_SEGMENT_DURATION_S)],
    "median cog at its limit": [
        (0.0, 0.025, engine.MIN_SIBILANT_COG_HZ),
        (0.025, 0.05, engine.MIN_SIBILANT_COG_HZ),
    ],
}


@pytest.mark.parametrize("frames", SEGMENT_LIMITS.values(), ids=SEGMENT_LIMITS.keys())
def test_segment_rules_at_their_limits_match_the_engine(
    frames: list[tuple[float, ...]],
) -> None:
    """Each rule keeps its frames at equality: ``gap <= limit`` merges, ``duration < 0.040``
    and ``median(cog) < 4500`` reject nothing."""
    assert GAP_START - GAP_END == engine.MAX_SEGMENT_GAP_S + 1e-9
    pairs = [_candidate(*frame) for frame in frames]
    expected = engine.form_sibilant_segments([reference for reference, _ in pairs])
    actual = vocal_analyzer_core.form_sibilant_segments([rust for _, rust in pairs])
    assert len(expected) == 1
    assert [(s.start_time, s.end_time, len(s.frames)) for s in actual] == [
        (s.start_time, s.end_time, len(s.frames)) for s in expected
    ]


def test_the_decision_takes_the_engine_keywords() -> None:
    """The live path passes ``voiced_times=np.array([])``; a non-empty array needs the
    voiced-time veto, which is not ported, and raises."""
    frame = _fricative_frame(1.0)
    trace = trace_view(frame, float(EXACT_RATE), 0.25)
    assert trace.view is not None
    view = vocal_analyzer_core.build_sibilant_frame_view(
        frame, float(EXACT_RATE), start_time_s=0.25
    )
    peak = trace.view.high_power
    decision = trace_decision(trace, peak, trace.high_tolerance)
    expected = engine.decide_sibilant_candidate_frame(
        trace.view, peak_high_power=peak, voiced_times=np.array([])
    )
    actual = vocal_analyzer_core.decide_sibilant_candidate_frame(
        view, peak_high_power=peak, voiced_times=np.array([])
    )
    assert expected is not None and actual is not None and not decision.verdict_tie
    _assert_candidate_matches(decision, expected, actual)
    with pytest.raises(ValueError, match="voiced_times must be empty"):
        vocal_analyzer_core.decide_sibilant_candidate_frame(
            view, peak_high_power=peak, voiced_times=np.array([0.375])
        )


@pytest.mark.parametrize(
    "frame",
    [np.zeros(400), np.full(400, 0.25), np.array([0.5, -0.5]), np.array([0.3])],
    ids=["zeros", "constant", "two samples", "one sample"],
)
def test_edge_frames_build_the_engine_view(frame: np.ndarray) -> None:
    trace = trace_view(frame, 16_000.0, 0.0)
    actual = vocal_analyzer_core.build_sibilant_frame_view(frame, 16_000.0, start_time_s=0.0)
    expected = trace.view
    assert (actual is None) == (expected is None)
    if expected is not None:
        assert trace.bin_error is not None
        assert actual.zero_crossing_rate == expected.zero_crossing_rate
        assert np.array_equal(actual.freqs, expected.freqs)
        assert np.all(np.abs(actual.power - expected.power) <= trace.bin_error)
