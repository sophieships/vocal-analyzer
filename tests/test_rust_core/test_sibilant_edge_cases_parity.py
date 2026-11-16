"""Edge and limit cases of the sibilant port, through the binding, against the reference.

Constructed inputs that the replay of ``test_sibilants_parity.py`` does not reach: the
reference's argument errors; frames too short or flat for a spectrum; a frame whose
NumPy spectrum has an exactly zero moment-band bin, and one whose bin lies just above its
bound; the decision's ``voiced_times`` keyword; the candidate frame's constructor; the
trailing window's ``end < cutoff`` at equality for the frame window, the candidates and
the peak queue; and each segment rule (gap, duration, median centre of gravity) with its
input exactly at the limit. Bounds and ties are those of ``test_sibilants_parity.py``
(``sibilant_trace``).
"""

from __future__ import annotations

import dataclasses
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.accumulator_calls import SibilantRecording, sibilant_accumulator
from tests.test_rust_core.sibilant_trace import MAX_EXPONENT, trace_decision, trace_view
from tests.test_rust_core.test_sibilants_parity import (
    CANDIDATE_FIELDS,
    EXACT_FIELDS,
    ROUNDING,
    _assert_candidate_matches,
)
from vocal_analyzer.engine import sibilants as engine
from vocal_analyzer.realtime import analyzer, sibilants
from vocal_analyzer.realtime.models import RealtimeConfig

# A rate and frame length whose frame duration, 0.25 s, and frame times are exact.
EXACT_RATE, EXACT_FRAME = 16_384, 4_096


def _fricative_frame(scale: float) -> np.ndarray:
    """Four tones between 5 and 6.7 kHz: a peaky high band that passes every threshold."""
    t = np.arange(EXACT_FRAME) / EXACT_RATE
    tones = ((5000, 0.3), (5600, 1.1), (6100, 2.0), (6700, 0.7))
    return scale * sum(0.1 * np.sin(2 * np.pi * f * t + phase) for f, phase in tones)


def test_accumulator_rejects_what_the_reference_rejects() -> None:
    for accumulator_type in (
        sibilants.StreamingSibilantAccumulator,
        vocal_analyzer_core.StreamingSibilantAccumulator,
    ):
        with pytest.raises(ValueError, match="sample_rate_hz must be positive"):
            accumulator_type(sample_rate_hz=0)
        with pytest.raises(ValueError, match="window_duration_s must be finite and positive"):
            accumulator_type(sample_rate_hz=16_000, window_duration_s=float("inf"))
        accumulator = accumulator_type(sample_rate_hz=16_000)
        assert accumulator.metrics().reasons == ("warming_up",)
        accumulator.add_samples(np.full(400, 0.1), start_time_s=1.0)
        with pytest.raises(ValueError, match="start_time_s must be monotonic"):
            accumulator.add_samples(np.full(400, 0.1), start_time_s=0.5)
        with pytest.raises(ValueError, match="end_time_s must be greater than start_time_s"):
            accumulator.add_samples(np.zeros(0), start_time_s=2.0)
        with pytest.raises(ValueError, match="start_time_s must be finite and non-negative"):
            accumulator.add_samples(np.zeros(4), start_time_s=float("nan"))
        assert accumulator.frame_count == 1
        low = accumulator_type(sample_rate_hz=8_000)
        assert low.add_samples(np.ones(200), start_time_s=0.0) is None
        assert low.metrics().reasons == ("insufficient_signal",)
        assert low.metrics().segment_count == 0


def _assert_estimates_equal(actual: Any, expected: Any) -> None:
    for name in (*ROUNDING, "confidence", "reasons", "segment_count", "total_duration_s"):
        assert getattr(actual, name) == getattr(expected, name), name


def test_trailing_window_limits_match_the_reference() -> None:
    """A loud frame ending at 0.5 s, then one 60 dB quieter ending at 2.5 s, with a 2 s
    window: the cutoff, 0.5 s, equals the loud frame's end, so ``end < cutoff`` keeps it in
    the frame window, among the candidates and at the head of the peak queue, and the
    level threshold (-50 dB on that peak) rejects the quiet frame."""
    reference = sibilants.StreamingSibilantAccumulator(
        sample_rate_hz=EXACT_RATE, window_duration_s=2.0
    )
    rust = vocal_analyzer_core.StreamingSibilantAccumulator(
        sample_rate_hz=EXACT_RATE, window_duration_s=2.0
    )
    for scale, start_time_s in ((1.0, 0.25), (1e-3, 2.25)):
        frame = _fricative_frame(scale)
        expected = reference.add_samples(frame, start_time_s=start_time_s)
        actual = rust.add_samples(frame, start_time_s=start_time_s)
        assert (actual is None) == (expected is None), start_time_s
        assert rust.frame_count == reference.frame_count, start_time_s
        _assert_estimates_equal(rust.metrics(), reference.metrics())
    # The limits were reached: both frames are in the window, the quiet one rejected.
    assert reference.frame_count == 2 and expected is None
    assert reference.metrics().segment_count == 1


def test_candidate_frame_takes_each_field_where_the_reference_does() -> None:
    """Ten distinct values, positional and by keyword: every field reads back as the
    reference dataclass's does."""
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
def test_segment_rules_at_their_limits_match_the_reference(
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


def _zero_bin_frame() -> np.ndarray:
    """A 25 ms, 48 kHz float32 frame of 1-8 kHz noise whose 8 kHz bin is within its bound
    of zero: two samples cancel the bin in exact arithmetic, and the first two take the
    float32 values that make NumPy's rounded sum exactly zero on macOS arm64. On Linux,
    where NumPy rounds the sum differently, the bin power is about 5e-33 (x86_64 and
    aarch64)."""
    n, rate, k = 1200, 48_000, 200
    window = np.hamming(n)
    freqs = np.fft.rfftfreq(n, d=1 / rate)
    phases = np.random.default_rng(23).uniform(0, 2 * np.pi, len(freqs))
    spectrum = np.where((freqs >= 1000) & (freqs < 8000), np.exp(phases * 1j), 0j)
    frame = np.fft.irfft(spectrum, n=n) / window
    frame = frame / np.max(np.abs(frame)) * 0.5
    frame[:2] = 0
    residual = np.fft.rfft(frame * window)[k]
    positions = np.array([600, 601])
    basis = window[positions] * np.exp(-2j * np.pi * k * positions / n)
    frame[positions] += np.linalg.solve(
        np.array([basis.real, basis.imag]), -np.array([residual.real, residual.imag])
    )
    frame = frame.astype(np.float32)
    frame[:2] = np.float32(-1.5861694e-08), np.float32(-1.10939084e-07)
    return frame


def _replay_one_frame(frame: np.ndarray, name: str) -> SibilantRecording:
    """The analyzer over 15 ms of silence and then ``frame``, its sibilant calls recorded
    and repeated in Rust; every call outside the ties agrees."""
    recording = SibilantRecording()
    stream = np.concatenate([np.zeros(720, dtype=np.float32), frame])
    with pytest.MonkeyPatch.context() as patch:
        accumulator = sibilant_accumulator(recording, name)
        patch.setattr(analyzer, "StreamingSibilantAccumulator", accumulator)
        config = RealtimeConfig(
            sample_rate_hz=48_000, enabled_metrics=("levels", "pitch", "sibilants")
        )
        live = analyzer.StreamingAnalyzer(config)
        for start in (0, 960):
            chunk = stream[start : start + 960]
            live.accept_samples(chunk, sample_rate_hz=48_000, timestamp_s=start / 48_000)
    for call in recording.frames:
        if not (call.view_tied or (call.decision is not None and call.decision.verdict_tie)):
            _assert_candidate_matches(call)
    return recording


def test_a_bin_within_its_bound_of_zero_ties_the_flatness() -> None:
    """``_band_flatness`` returns 0 when a moment-band bin is <= 0. On macOS arm64 NumPy's
    8 kHz bin power on this frame is exactly 0, so the reference accepts the candidate;
    Rust's is 4.0e-31 (bound 4.7e-24), its flatness 0.675 > 0.45, and it rejects it. On
    every platform the bin is within its bound of zero, so the flatness decision is a tie
    and the verdict is excluded; every other decision of the replay still agrees."""
    recording = _replay_one_frame(_zero_bin_frame(), "zero-bin-48000")
    decision = recording.frames[-1].decision
    assert decision is not None and decision.zero_bin_ties == 1
    assert "flatness" in decision.ties and decision.verdict_tie


def _frame_with_a_bin_just_above_its_bound() -> np.ndarray:
    """The zero-bin frame with its first two samples moved until the 8 kHz bin power P
    exceeds its bound E by less than 1 / (2 N MAX_EXPONENT) of E, N being the moment band's
    bin count. That bin's log bound E / (P - E) is then above 2 N MAX_EXPONENT on its own,
    so the mean log bound passes the float range of exp.

    The window is about 4e-6 of E wide, one float32 step of either sample moves P further
    than that, and NumPy rounds this bin differently on each platform. So the samples are
    searched for on the platform that runs the test: for each frame[0], one float32 step at
    a time, frame[1] is bisected over its float32 values to the one where P first exceeds
    E. On 15 Nov 2026 the search took 141 steps of frame[0] on macOS arm64, 164 on x86_64
    Linux and 28 on aarch64 Linux, under a second each."""
    frame = _zero_bin_frame()
    rate, k = 48_000.0, 200

    def excess(first: int, second: int) -> float:
        moved = frame.copy()
        moved[:2] = np.array([first, second], dtype=np.int32).view(np.float32)
        trace = trace_view(moved, rate, 0.0)
        assert trace.view is not None and trace.bin_error is not None
        return float(trace.view.power[k] / trace.bin_error[k] - 1.0)

    base = trace_view(frame, rate, 0.0).view
    assert base is not None
    in_band = (base.freqs >= engine.MOMENT_BAND_LOW_HZ) & (base.freqs <= engine.MOMENT_BAND_HIGH_HZ)
    limit = 1 / (2 * int(np.count_nonzero(in_band)) * MAX_EXPONENT)
    first = int(frame[:1].view(np.int32)[0])
    within = int(frame[1:2].view(np.int32)[0])
    beyond = int((frame[1:2] + np.float32(1e-10)).view(np.int32)[0])
    for step in range(2_000):
        lo, hi = within, beyond
        if excess(first + step, lo) > 0 or excess(first + step, hi) <= 0:
            continue
        while abs(hi - lo) > 1:
            mid = (lo + hi) // 2
            if excess(first + step, mid) > 0:
                hi = mid
            else:
                lo = mid
        if excess(first + step, hi) < limit:
            frame[:2] = np.array([first + step, hi], dtype=np.int32).view(np.float32)
            return frame
    pytest.fail("no float32 pair within 2,000 steps puts the 8 kHz bin just above its bound")


def test_a_bin_just_above_its_bound_ties_the_flatness() -> None:
    """A moment-band bin just above its bound is no zero-bin tie, but its log bound puts
    the mean log bound past the float range of exp, so the flatness bound is infinite and
    the flatness decision a tie. The high-band ratio, 0.571, passes, so the reference
    reaches the flatness check."""
    recording = _replay_one_frame(_frame_with_a_bin_just_above_its_bound(), "near-zero-bin-48000")
    decision = recording.frames[-1].decision
    assert decision is not None and decision.zero_bin_ties == 0
    assert "flatness" in decision.ties and decision.verdict_tie


def test_the_decision_takes_the_reference_keywords() -> None:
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
    for name in EXACT_FIELDS:
        assert getattr(actual, name) == getattr(expected, name), name
    for name in CANDIDATE_FIELDS:
        difference = abs(getattr(actual, name) - getattr(expected, name))
        assert difference <= decision.tolerances[name], name
    with pytest.raises(ValueError, match="voiced_times must be empty"):
        vocal_analyzer_core.decide_sibilant_candidate_frame(
            view, peak_high_power=peak, voiced_times=np.array([0.375])
        )


@pytest.mark.parametrize(
    "frame",
    [np.zeros(400), np.full(400, 0.25), np.array([0.5, -0.5]), np.array([0.3])],
    ids=["zeros", "constant", "two samples", "one sample"],
)
def test_edge_frames_build_the_reference_view(frame: np.ndarray) -> None:
    trace = trace_view(frame, 16_000.0, 0.0)
    actual = vocal_analyzer_core.build_sibilant_frame_view(frame, 16_000.0, start_time_s=0.0)
    expected = trace.view
    assert (actual is None) == (expected is None)
    if expected is not None:
        assert trace.bin_error is not None
        assert actual.zero_crossing_rate == expected.zero_crossing_rate
        assert np.array_equal(actual.freqs, expected.freqs)
        assert np.all(np.abs(actual.power - expected.power) <= trace.bin_error)
