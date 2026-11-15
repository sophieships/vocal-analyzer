"""Every live-quality and sibilant call ``StreamingAnalyzer`` makes, traced and repeated.

The reference analyzer runs with every live metric enabled on the 40 replay streams, the
8 octave-scenario streams (``analyzer_calls.octave_streams``) and the sibilant streams
below. ``estimate_live_quality`` is wrapped where ``realtime/analyzer.py`` imports it:
each call is answered by the reference, traced (``quality_trace``) and repeated through
the binding. ``StreamingSibilantAccumulator`` is replaced by a subclass that drives a
Rust accumulator in lockstep: each ``add_samples`` is traced (``sibilant_trace``) and
repeated, with the Rust frame view built from the same frame, and each ``metrics`` call
keeps both results with the reference's unrounded aggregate and both segment lists.

The replay set's recordings stop at 4 s. cmu-slt-a0001.wav is 3.4 s long, so the replay
set already holds all of its /s/ ("Steels", "etc."); jfk.wav runs 11 s, and
``sibilant_streams`` adds it in full at both microphone rates. None of its frames reaches
the detector (no frame has half its power in 4-8 kHz), so it adds 11 s of real speech
on the rejecting side. The repo holds no other recorded speech.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers import streaming_audio as audio
from tests.test_rust_core import replay
from tests.test_rust_core.analyzer_calls import ENABLED_METRICS, octave_streams
from tests.test_rust_core.foundation_frames import chunk_timestamps, streams
from tests.test_rust_core.quality_trace import QualityTrace, trace_live_quality
from tests.test_rust_core.replay import MICROPHONE_RATES, RECORDINGS, ReplayStream
from tests.test_rust_core.sibilant_trace import (
    MOMENTS,
    DecisionTrace,
    ViewTrace,
    trace_decision,
    trace_view,
)
from vocal_analyzer.engine import sibilants as engine
from vocal_analyzer.realtime import analyzer, sibilants
from vocal_analyzer.realtime.models import RealtimeConfig


@dataclass(frozen=True)
class QualityCall:
    stream: str
    trace: QualityTrace
    actual: Any
    # Rust's estimate before rounding, through the path that publishes ``actual``.
    unrounded: Any
    # Rust's ``estimate_f0`` confidence on the centred window, the operand of the
    # periodicity decisions, where the reference reaches it.
    periodicity: float | None = None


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


@dataclass
class MetricsCall:
    stream: str
    # Indices into ``Recording.frames`` of the reference's trailing frame window, and of
    # the frames whose candidates it holds.
    frames: range
    window: list[int]
    expected: Any
    actual: Any
    # The reference's segments and their Rust counterparts from the Rust candidates.
    segments: list[engine.SibilantSegment]
    actual_segments: list[Any]
    unrounded: dict[str, float] = field(default_factory=dict)
    # Rust's unrounded median of segment medians over its own segments.
    actual_unrounded: dict[str, float] = field(default_factory=dict)


@dataclass
class Recording:
    quality: list[QualityCall] = field(default_factory=list)
    frames: list[FrameCall] = field(default_factory=list)
    metrics: list[MetricsCall] = field(default_factory=list)


def sibilant_streams() -> list[ReplayStream]:
    result = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replay, "RECORDING_SECONDS", 60.0)
        for rate in MICROPHONE_RATES:
            samples = np.asarray(replay._recording(RECORDINGS["jfk"], rate), dtype=np.float32)
            sizes = tuple(len(chunk) for chunk in audio.chunk_20ms(samples, rate))
            result.append(ReplayStream(f"jfk-full-{rate}-20ms", samples, rate, sizes))
    return result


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
    return {
        name: float(np.median([engine._segment_median(segment, name) for segment in segments]))
        for name in ("center_of_gravity_hz", "spread_hz", "skewness", "kurtosis")
    }


def _accumulator(recording: Recording, stream: str) -> type[sibilants.StreamingSibilantAccumulator]:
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
                )
            )
            return expected

        def metrics(self) -> Any:
            expected = super().metrics()
            window = [self.candidate_index[id(frame)] for frame in self._candidate_frames]
            segments = engine.form_sibilant_segments(list(self._candidate_frames))
            rust_window = [self.rust_candidates[i] for i in window if i in self.rust_candidates]
            rust_segments = vocal_analyzer_core.form_sibilant_segments(rust_window)
            rust_medians = {}
            if rust_segments:
                medians = vocal_analyzer_core._segment_moment_medians(rust_segments)
                rust_medians = dict(zip(MOMENTS, medians, strict=True))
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
                    rust_medians,
                )
            )
            return expected

    return LockstepAccumulator


def _quality(recording: Recording, stream: str) -> Any:
    def estimate_live_quality(samples: np.ndarray, *, sample_rate_hz: int) -> Any:
        trace = trace_live_quality(samples, sample_rate_hz=sample_rate_hz)
        actual = vocal_analyzer_core.estimate_live_quality(samples, sample_rate_hz=sample_rate_hz)
        unrounded = vocal_analyzer_core.estimate_live_quality_unrounded(
            samples, sample_rate_hz=sample_rate_hz
        )
        periodicity = None
        if trace.periodicity is not None:
            mono = np.asarray(samples, dtype=np.float64)
            centered = mono - float(np.mean(mono))
            pitch = vocal_analyzer_core.estimate_f0(
                centered, sample_rate_hz=sample_rate_hz, min_confidence=0.0
            )
            periodicity = pitch.confidence
        recording.quality.append(QualityCall(stream, trace, actual, unrounded, periodicity))
        return trace.result

    return estimate_live_quality


def live_streams() -> list[ReplayStream]:
    return [*streams(), *octave_streams(), *sibilant_streams()]


@cache
def recorded_calls() -> Recording:
    recording = Recording()
    for stream in live_streams():
        name = stream.name
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(analyzer, "estimate_live_quality", _quality(recording, name))
            patch.setattr(analyzer, "StreamingSibilantAccumulator", _accumulator(recording, name))
            config = RealtimeConfig(
                sample_rate_hz=stream.sample_rate_hz, enabled_metrics=ENABLED_METRICS
            )
            live = analyzer.StreamingAnalyzer(config)
            for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
                live.accept_samples(
                    chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
                )
    return recording
