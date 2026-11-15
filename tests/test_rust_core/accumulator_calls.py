"""The resonance and sibilant accumulator recorders that ``analyzer_calls`` installs.

``StreamingResonanceAccumulator`` is replaced by a subclass that logs the constructor
arguments, every ``add_samples`` call (samples and ``min_rms``) with the ``frame_count``
after it, and every ``metrics`` result with the rows in its trailing window.
``resonance._voiced_frame_formants`` and ``resonance.estimate_frame_formants`` are
wrapped where the accumulator calls them: each frame keeps the unsettled decisions of
its pitch gate's call (traced by ``analyzer_calls``) and, when voiced, the LPC frame and
its formant trace (``formant_trace``).

``StreamingSibilantAccumulator`` is replaced by a subclass that drives a Rust
accumulator in lockstep: each ``add_samples`` is traced (``sibilant_trace``) and
repeated, with the Rust frame view built from the same frame, and each ``metrics`` call
keeps both results, Rust's ``metrics_unrounded``, the reference's unrounded aggregate
and both segment lists.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import vocal_analyzer_core

from tests.test_rust_core.formant_trace import FormantTrace, trace_frame_formants
from tests.test_rust_core.sibilant_trace import (
    MOMENTS,
    DecisionTrace,
    ViewTrace,
    trace_decision,
    trace_view,
)
from vocal_analyzer.engine import sibilants as engine
from vocal_analyzer.realtime import resonance, sibilants
from vocal_analyzer.realtime.models import RealtimeResonanceEstimate


@dataclass(frozen=True)
class FormantCall:
    stream: str
    frame: np.ndarray
    kwargs: dict[str, Any]
    result: tuple[float, float, float] | None
    trace: FormantTrace


@dataclass(frozen=True)
class FrameRow:
    """One ``_voiced_frame_formants`` call: the row it added to the accumulator."""

    pitch_unsettled: frozenset[str]
    formant_call: int | None
    result: tuple[float, float, float] | None


@dataclass
class AccumulatorLog:
    stream: str
    kwargs: dict[str, Any]
    # ("add", samples, min_rms, frame_count) or ("metrics", estimate, window row ids).
    events: list[tuple[Any, ...]] = field(default_factory=list)


@dataclass
class ResonanceRecording:
    formant_calls: list[FormantCall] = field(default_factory=list)
    rows: list[FrameRow] = field(default_factory=list)
    accumulators: list[AccumulatorLog] = field(default_factory=list)


@dataclass
class FrameCall:
    stream: str
    is_voiced: bool
    # Whether each side built a view, and whether a bound reaches a band power's zero.
    views: tuple[bool, bool]
    view_tied: bool
    # Per view field, (|Rust - reference|, tolerance); "power" is the largest per-bin
    # ratio of the difference to its bound, with the count of bins that differ.
    view_errors: dict[str, tuple[float, float]]
    view_exact: bool
    decision: DecisionTrace | None
    expected: engine.SibilantCandidateFrame | None
    actual: Any
    # Comparisons of this view's high power with the trailing peak queue's entries
    # (``_track_high_power``'s ``<=``), and how many lie within the two bounds.
    peak_comparisons: int = 0
    peak_ties: int = 0
    # The reference's and Rust's public ``frame_count`` after the call.
    frame_counts: tuple[int, int] = (0, 0)


@dataclass
class MetricsCall:
    stream: str
    # Indices into ``SibilantRecording.frames`` of the reference's trailing frame window,
    # and of the frames whose candidates it holds.
    frames: range
    window: list[int]
    expected: Any
    actual: Any
    # The reference's segments and their Rust counterparts from the Rust candidates.
    segments: list[engine.SibilantSegment]
    actual_segments: list[Any]
    # The reference's aggregate before rounding, re-derived in its order.
    unrounded: dict[str, float] = field(default_factory=dict)
    # Rust's estimate before rounding, through the path that publishes ``actual``.
    actual_unrounded: Any = None


@dataclass
class SibilantRecording:
    frames: list[FrameCall] = field(default_factory=list)
    metrics: list[MetricsCall] = field(default_factory=list)


def resonance_frame_wrappers(
    recording: ResonanceRecording, stream: str, estimates: list[Any]
) -> dict[str, Any]:
    """``estimates``: the analyzer recorder's pitch calls, which hold each gate's trace."""
    original_frame = resonance._voiced_frame_formants
    original_formants = resonance.estimate_frame_formants

    def estimate_frame_formants(frame: np.ndarray, **kwargs: Any) -> Any:
        result = original_formants(frame, **kwargs)
        trace_kwargs = {key: kwargs[key] for key in ("sample_rate_hz", "formant_ceiling_hz")}
        trace = trace_frame_formants(
            frame,
            min_rms=kwargs.get("min_rms", 1e-4),
            peak_filter=kwargs["peak_filter"],
            **trace_kwargs,
        )
        recording.formant_calls.append(
            FormantCall(stream, np.array(frame, copy=True), kwargs, result, trace)
        )
        return result

    def voiced_frame_formants(frame: np.ndarray, **kwargs: Any) -> Any:
        before, pitch_call = len(recording.formant_calls), len(estimates)
        result = original_frame(frame, **kwargs)
        # The gate's estimate_f0 is the first pitch call inside the frame.
        gate = estimates[pitch_call]
        assert gate.site == "resonance", gate.site
        call = before if len(recording.formant_calls) > before else None
        recording.rows.append(FrameRow(frozenset(gate.trace.unsettled), call, result))
        return result

    return {
        "_voiced_frame_formants": voiced_frame_formants,
        "estimate_frame_formants": estimate_frame_formants,
    }


def resonance_accumulator(
    recording: ResonanceRecording, stream: str
) -> type[resonance.StreamingResonanceAccumulator]:
    class RecordingAccumulator(resonance.StreamingResonanceAccumulator):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.log = AccumulatorLog(stream, kwargs)
            self.row_ids: list[int] = []
            recording.accumulators.append(self.log)

        def add_samples(self, samples: np.ndarray, *, min_rms: float = 1e-4) -> None:
            before = len(recording.rows)
            super().add_samples(samples, min_rms=min_rms)
            self.row_ids.extend(range(before, len(recording.rows)))
            copied = np.array(samples, dtype=np.float32, copy=True)
            self.log.events.append(("add", copied, min_rms, self.frame_count))

        def metrics(self) -> RealtimeResonanceEstimate:
            estimate = super().metrics()
            window = tuple(self.row_ids[len(self.row_ids) - self.frame_count :])
            self.log.events.append(("metrics", estimate, window if self.frame_count else ()))
            return estimate

    return RecordingAccumulator


def _view_errors(trace: ViewTrace, rust_view: Any) -> dict[str, tuple[float, float]]:
    view = trace.view
    assert view is not None and trace.bin_error is not None
    difference = np.abs(rust_view.power - view.power)
    ratio = float(np.max(difference / np.maximum(trace.bin_error, np.finfo(float).tiny)))
    return {
        "power": (ratio, float(np.count_nonzero(difference))),
        "high_power": (abs(rust_view.high_power - view.high_power), trace.high_tolerance),
        "total_power": (abs(rust_view.total_power - view.total_power), trace.total_tolerance),
    }


def _unrounded(segments: list[engine.SibilantSegment]) -> dict[str, float]:
    moments = {
        name: float(np.median([engine._segment_median(segment, name) for segment in segments]))
        for name in MOMENTS
    }
    return {**moments, "total_duration_s": float(sum(segment.duration for segment in segments))}


def sibilant_accumulator(
    recording: SibilantRecording, stream: str
) -> type[sibilants.StreamingSibilantAccumulator]:
    class LockstepAccumulator(sibilants.StreamingSibilantAccumulator):
        def __init__(self, *, sample_rate_hz: int, window_duration_s: float = 1.0) -> None:
            super().__init__(sample_rate_hz=sample_rate_hz, window_duration_s=window_duration_s)
            self.rust = vocal_analyzer_core.StreamingSibilantAccumulator(
                sample_rate_hz=sample_rate_hz, window_duration_s=window_duration_s
            )
            # (end time, high-power bound) of every view, and each frame's candidates.
            self.high_bounds: list[tuple[float, float]] = []
            self.candidate_index: dict[int, int] = {}
            self.rust_candidates: dict[int, Any] = {}

        def add_samples(
            self, frame: np.ndarray, *, start_time_s: float, is_voiced: bool = False
        ) -> engine.SibilantCandidateFrame | None:
            index = len(recording.frames)
            samples = np.asarray(frame, dtype=np.float64)
            rate = float(self.sample_rate_hz)
            trace = trace_view(samples, rate, start_time_s)
            rust_view = vocal_analyzer_core.build_sibilant_frame_view(
                samples, rate, start_time_s=start_time_s
            )
            queue_before = list(self._peak_high_powers)
            expected = super().add_samples(frame, start_time_s=start_time_s, is_voiced=is_voiced)
            actual = self.rust.add_samples(frame, start_time_s=start_time_s, is_voiced=is_voiced)
            view, decision = trace.view, None
            errors: dict[str, tuple[float, float]] = {}
            exact = True
            if view is not None and rust_view is not None:
                errors = _view_errors(trace, rust_view)
                exact = (
                    np.array_equal(rust_view.freqs, view.freqs)
                    and (rust_view.start_time, rust_view.end_time, rust_view.center_time)
                    == (view.start_time, view.end_time, view.center_time)
                    and rust_view.zero_crossing_rate == view.zero_crossing_rate
                )
            comparisons = ties = 0
            if view is not None:
                bounds = dict(self.high_bounds)
                end = view.end_time
                cutoff = end - self.window_duration_s
                # The queue as ``_track_high_power`` sees it after evicting by time (exact),
                # compared from the back until an entry exceeds the new high power.
                queue = [entry for entry in queue_before if entry[0] >= cutoff]
                for entry_end, entry_high in reversed(queue):
                    comparisons += 1
                    bound = bounds[entry_end] + trace.high_tolerance
                    ties += abs(entry_high - view.high_power) <= bound
                    if not entry_high <= view.high_power:
                        break
                self.high_bounds.append((end, trace.high_tolerance))
                peak_tolerance = max(b for t, b in self.high_bounds if t >= cutoff)
                if not is_voiced:
                    peak = self._peak_high_powers[0][1]
                    decision = trace_decision(trace, peak, peak_tolerance)
            if expected is not None:
                self.candidate_index[id(expected)] = index
            if actual is not None:
                self.rust_candidates[index] = actual
            recording.frames.append(
                FrameCall(
                    stream,
                    is_voiced,
                    (view is not None, rust_view is not None),
                    trace.tied,
                    errors,
                    exact,
                    decision,
                    expected,
                    actual,
                    comparisons,
                    ties,
                    (self.frame_count, self.rust.frame_count),
                )
            )
            return expected

        def metrics(self) -> Any:
            expected = super().metrics()
            window = [self.candidate_index[id(frame)] for frame in self._candidate_frames]
            segments = engine.form_sibilant_segments(list(self._candidate_frames))
            rust_window = [self.rust_candidates[i] for i in window if i in self.rust_candidates]
            rust_segments = vocal_analyzer_core.form_sibilant_segments(rust_window)
            recording.metrics.append(
                MetricsCall(
                    stream,
                    range(len(recording.frames) - len(self._frame_windows), len(recording.frames)),
                    window,
                    expected,
                    self.rust.metrics(),
                    segments,
                    rust_segments,
                    _unrounded(segments) if segments else {},
                    self.rust.metrics_unrounded(),
                )
            )
            return expected

    return LockstepAccumulator
