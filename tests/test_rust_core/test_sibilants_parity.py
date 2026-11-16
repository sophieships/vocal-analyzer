"""The Rust sibilant accumulator reproduces ``realtime/sibilants.py`` on every analyzer call.

Inputs (``analyzer_calls.py``): every ``add_samples`` and ``metrics`` call the reference
``StreamingAnalyzer`` makes on its ``StreamingSibilantAccumulator`` over the 40 replay
streams, the 8 octave-scenario streams and the 2 full-length jfk.wav streams (2 s
trailing window, the analyzer's 25 ms frames and voicing veto), repeated in lockstep on a
Rust accumulator; each frame is also passed to the Rust ``build_sibilant_frame_view``.

Exact by construction: frame times (one division and two additions in the reference's
order), the zero-crossing rate (a count over the same signs), the bin frequencies
(``rfftfreq``), the trailing-window bookkeeping, and so the gap (``<= 0.010 + 1e-9``)
and duration (``< 0.040``) rules of ``form_sibilant_segments``, each segment's duration,
``segment_count`` and the confidence label. To rounding, with u = 2**-53:

- Frame view: the Hamming-windowed spectrum differs by E per bin (the FFT bound of
  ``test_fft_parity.py`` on the frame length, plus 2**-50 sqrt(n) ||x|| for the window),
  so each power by e_k = 2 |X_k| E + E**2 + 6u P_k; a band power, a pairwise sum in the
  same order over the same bins, by sum(e) + 2 gamma_n sum(P) (``sibilant_trace``).
- ``high_band_ratio`` h / T: (dh + r dT) / (T - dT) + 2u r.
- ``high_band_db_relative`` 10 log10(h / peak): the trailing peak is the largest high
  power in the window on each side, so it differs by at most the largest dh there;
  (10 / ln 10) rho (1 + rho) with rho = dh / (h - dh) + dpeak / (peak - dpeak), plus
  two ulps of log10 and the scalar steps.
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
segment list in the reference's order and asserts them equal to the reference's): the
view's band powers against zero; ``peak_high_power <= 0``; the moments being defined (T
and the variance against their bounds); ``high_band_ratio < 0.5``, ``flatness > 0.45``
and ``high_band_db_relative < -50`` within their bounds; each moment-band bin within its
bound of zero, a tied ``bin <= 0`` in ``_band_flatness``, which makes the flatness a
tie; the zero-crossing threshold, the gap and the duration rule, exact, so tied only at
equality; ``median(cog) < 4500`` within the largest cog bound of the group; and the
trailing-peak queue's ``<=`` within the two entries' bounds. Every threshold is checked,
also those an early return skips. A verdict tie is a frame whose verdict a tied
threshold can flip; it excludes that frame and every metrics call whose window holds it.
A segment tie excludes its window's segment list and metrics. The published moments are
``round(x, 1)`` (centre, spread) and ``round(x, 3)`` (skewness, kurtosis) of the median
of segment medians, which moves by at most the largest bound in the window. Rust's
values before rounding (the accumulator's ``metrics_unrounded``, which ``metrics``
rounds in one place) are held to that bound and, away from rounding ties, round to the
reference's published values; within the bound of a rounding boundary the published
values may differ by one step.

The total duration is the builtin ``sum`` over the n segments' exact ``float`` durations,
so the reference's order depends on the Python version: sequential before 3.12,
compensated (Neumaier) from 3.12. Rust sums sequentially. The sequential sum lies within
gamma_(n-1) sum|d| of the exact sum and the compensated one within u of it, so the two
orders differ by at most gamma_n sum|d|, the unrounded value's tolerance; within it of a
boundary of ``round(x, 3)`` the published value may differ by one step.

Measured on macOS arm64 (NumPy 2.4.4) over 4,192 frames (4,080 views, 2,513 voiced, so
1,567 decided):

- Views: built on the same 4,080 frames; times, frequencies and zero-crossing rates equal
  on every view; per-bin powers differ on every view (up to 601 bins), by at most 0.29%
  of their bound; high band power differs on 3,647 views, by at most 9.1e-13 (0.023% of
  its bound); total power on 2,386, by at most 1.5e-10 (0.11%). 0 band-power ties.
- Verdicts: 253 candidates (fricative 100, alternating 94, cmu-slt 59; jfk.wav none);
  ties: 0 peak sign, 0 moments, 0 ratio, 0 zero-power bins, 0 flatness, 0 level, 1 zero
  crossings (a rate equal to 3,000 on cmu-slt-a0001-48000-awkward, rejected for other
  reasons); 0 verdict ties; every verdict agrees. Candidate fields differ by at most:
  cog 3.6e-12 Hz on 144 of 253 (0.13% of bound), spread 4.5e-13 Hz on 98 (0.041%),
  skewness 1.3e-14 on 239 (0.062%), kurtosis 5.3e-14 on 210 (0.013%), ratio 4.4e-16 on
  141 (0.0096%), level 2.7e-15 dB on 111 (0.016%).
- Peak queue: 7,515 comparisons, 136 ties (stationary sines and vowels, whose high
  power repeats frame to frame); 0 changed a verdict.
- Segments: 910 metrics calls with candidates; 5,458 gap, 1,765 duration and 1,040
  median-cog comparisons; 2 duration ties (a group exactly 40 ms long), 0 gap and 0
  median-cog ties; 908 segment lists with 920 segments compared, all equal.
- Metrics: 4,192 calls (128 moderate, 386 low, 3,678 unavailable), 514 with segments
  (cmu-slt 258, alternating 162, fricative 94; up to 4 segments); every published field
  equal; 0 rounding ties. Unrounded medians differ by at most: cog 3.6e-12 Hz (0.10% of
  bound), spread 2.3e-13 Hz (0.019%), skewness 8.4e-15 (0.058%), kurtosis 3.6e-14
  (0.0088%). The unrounded total duration of the 514 calls with segments is equal on
  Python 3.11; on Python 3.13 (NumPy 2.4.4) it differs on 1 call, by 1.1e-16 s (50% of
  its bound), with 0 rounding ties.
"""

from __future__ import annotations

import math
from collections import Counter

from tests.test_rust_core.accumulator_calls import (
    FrameCall,
    MetricsCall,
    SibilantRecording,
)
from tests.test_rust_core.analyzer_calls import recorded_calls
from tests.test_rust_core.fft_bound import UNIT_ROUNDOFF, gamma
from tests.test_rust_core.quality_trace import rounding_tie
from tests.test_rust_core.sibilant_trace import (
    MOMENTS,
    SegmentTrace,
    trace_segments,
)
from vocal_analyzer.engine import sibilants as engine

CANDIDATE_FIELDS = (*MOMENTS, "high_band_ratio", "high_band_db_relative", "zero_crossing_rate")
EXACT_FIELDS = ("start_time", "end_time", "center_time", "zero_crossing_rate")
ROUNDING = {"center_of_gravity_hz": 1, "spread_hz": 1, "skewness": 3, "kurtosis": 3}


def duration_bound(segments: list[engine.SibilantSegment]) -> float:
    """How far the sequential and the compensated sum of the durations can differ."""
    return gamma(len(segments)) * math.fsum(abs(segment.duration) for segment in segments)


def test_frame_views_match_on_every_frame() -> None:
    frames = recorded_calls().sibilants.frames
    assert sum(call.views[0] for call in frames) > 1000
    for call in frames:
        if call.view_tied:
            continue
        assert call.views[0] == call.views[1], call.stream
        if not call.views[0]:
            continue
        assert call.view_exact, call.stream
        for name, (difference, tolerance) in call.view_errors.items():
            if name == "power":
                assert difference <= 1.0, call.stream
            else:
                assert difference <= tolerance, (call.stream, name)


def test_frame_count_matches_after_every_call() -> None:
    frames = recorded_calls().sibilants.frames
    assert max(reference for reference, _ in (call.frame_counts for call in frames)) > 40
    for call in frames:
        reference, rust = call.frame_counts
        assert rust == reference, call.stream


def _assert_candidate_matches(call: FrameCall) -> None:
    expected, actual = call.expected, call.actual
    assert (actual is None) == (expected is None), (call.stream, expected, actual)
    if expected is None:
        return
    assert call.decision is not None
    for name in EXACT_FIELDS:
        assert getattr(actual, name) == getattr(expected, name), (call.stream, name)
    for name in CANDIDATE_FIELDS:
        difference = abs(getattr(actual, name) - getattr(expected, name))
        assert difference <= call.decision.tolerances[name], (call.stream, name)


def test_candidate_verdicts_match_outside_ties() -> None:
    frames = recorded_calls().sibilants.frames
    candidates = Counter(call.stream.split("-")[0] for call in frames if call.expected)
    # Synthetic frication, the alternating signal and real recorded /s/ all reach it.
    assert {"fricative", "alternating", "cmu"} <= set(candidates), candidates
    for call in frames:
        if call.is_voiced:
            assert call.expected is None and call.actual is None, call.stream
        if call.view_tied or (call.decision is not None and call.decision.verdict_tie):
            continue
        _assert_candidate_matches(call)


def _window_tied(recording: SibilantRecording, call: MetricsCall) -> bool:
    frames = [recording.frames[index] for index in call.frames]
    return any(
        frame.view_tied or (frame.decision is not None and frame.decision.verdict_tie)
        for frame in frames
    )


def _largest_bound(recording: SibilantRecording, call: MetricsCall, name: str) -> float:
    return max(recording.frames[index].decision.tolerances[name] for index in call.window)


def _segment_trace(recording: SibilantRecording, call: MetricsCall) -> SegmentTrace:
    frames = [recording.frames[index] for index in call.window]
    return trace_segments(
        [(frame.expected, frame.decision.tolerances["center_of_gravity_hz"]) for frame in frames]
    )


def test_peak_queue_ties_change_no_verdict() -> None:
    """A tie in the trailing-peak queue's ``<=`` can keep a different entry on the Rust
    side. The front is still the largest high power in the window, which differs from the
    reference's by at most the largest bound there (each decision's peak tolerance), so the
    tie reaches no output except through the level threshold, which is traced as a tie."""
    frames = recorded_calls().sibilants.frames
    assert sum(call.peak_comparisons for call in frames) > 1000
    tied_streams = {call.stream for call in frames if call.peak_ties}
    assert tied_streams
    for call in frames:
        if call.stream in tied_streams and not (call.decision and call.decision.verdict_tie):
            assert (call.actual is None) == (call.expected is None), call.stream


def test_segments_match_outside_ties() -> None:
    recording = recorded_calls().sibilants
    compared = 0
    for call in recording.metrics:
        if not call.window or _window_tied(recording, call):
            continue
        trace = _segment_trace(recording, call)
        if any(trace.ties.values()):
            continue
        compared += 1
        assert len(call.actual_segments) == len(trace.segments), call.stream
        for actual, expected in zip(call.actual_segments, trace.segments, strict=True):
            assert (actual.start_time, actual.end_time) == (expected.start_time, expected.end_time)
            assert actual.duration == expected.duration
            assert len(actual.frames) == len(expected.frames), call.stream
    assert compared > 500


def test_metrics_match_outside_ties() -> None:
    recording = recorded_calls().sibilants
    with_segments = 0
    for call in recording.metrics:
        expected, actual = call.expected, call.actual
        if _window_tied(recording, call):
            continue
        if call.window and any(_segment_trace(recording, call).ties.values()):
            continue
        context = (call.stream, expected)
        for name in ("confidence", "reasons", "segment_count"):
            assert getattr(actual, name) == getattr(expected, name), (name, *context)
        rust_unrounded = call.actual_unrounded
        for name in ("confidence", "reasons", "segment_count"):
            assert getattr(rust_unrounded, name) == getattr(expected, name), (name, *context)
        if not call.segments:
            assert actual.total_duration_s == expected.total_duration_s == 0.0, context
            assert actual.center_of_gravity_hz is None, context
            assert rust_unrounded.center_of_gravity_hz is None, context
            continue
        with_segments += 1
        duration = call.unrounded["total_duration_s"]
        bound = duration_bound(call.segments)
        assert abs(rust_unrounded.total_duration_s - duration) <= bound, context
        if rounding_tie(duration, bound, 3):
            assert abs(actual.total_duration_s - expected.total_duration_s) <= 1e-3, context
        else:
            assert round(rust_unrounded.total_duration_s, 3) == expected.total_duration_s
            assert actual.total_duration_s == expected.total_duration_s, context
        for name, digits in ROUNDING.items():
            unrounded = call.unrounded[name]
            assert round(unrounded, digits) == getattr(expected, name), (name, *context)
            bound = _largest_bound(recording, call, name) + 4 * UNIT_ROUNDOFF * abs(unrounded)
            value = getattr(rust_unrounded, name)
            assert abs(value - unrounded) <= bound, (name, *context)
            if rounding_tie(unrounded, bound, digits):
                assert abs(getattr(actual, name) - getattr(expected, name)) <= 10.0**-digits
            else:
                assert round(value, digits) == getattr(expected, name), (name, *context)
                assert getattr(actual, name) == getattr(expected, name), (name, *context)
    assert with_segments > 200
