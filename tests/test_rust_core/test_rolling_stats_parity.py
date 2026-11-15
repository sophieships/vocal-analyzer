"""The Rust rolling pitch statistics reproduce ``realtime/rolling_stats.py`` over the analyzer.

Inputs: the ``RollingPitchStats`` of each reference ``StreamingAnalyzer`` over the 40
replay streams and the 8 octave-scenario streams (``analyzer_calls.octave_streams``),
every live metric enabled, logs its constructor arguments and every ``add`` (timestamp
and the reference's ``PitchEstimate``) and ``rolling_metrics`` call in order. Each log is
replayed into a fresh Rust instance, comparing every ``RealtimeRollingMetrics`` field and
``rolling_frame_count`` after each call.

Exact by construction: both sides read the same estimates, so the window expiry
(``timestamp < latest - window``), the voiced-frame eligibility (prior overrides leave
the distribution), the minimum voiced frames and the confidence label's thresholds
(0.75/0.70, 0.40/0.45 on a rounded fraction and a pairwise ``np.mean``) decide on
bit-identical operands, so they have no ties. ``np.percentile``, ``np.mean`` and
``np.std`` run in NumPy's order (``vocal_core::numeric``), so the five percentiles, the
IQR, ``pitch_dynamism_quotient`` and ``percentage_voiced`` are exact before and after
``round(..., 1/3)``.

To rounding: ``std_dev_semitones`` = ``np.std(12 * np.log2(v / median))``. ``np.log2`` is
the platform's (taken as within 2 ulp) and ``libm::log2`` is within 1 ulp, so each
semitone value s_i differs by D_i <= 6u |s_i| from log2 plus 2u |s_i| from the two
products by 12. The pairwise mean of n values then differs by max D + 2 gamma_n S / n
(S = sum |s_i|), each deviation by twice that plus 2u max|e_i|, and the standard
deviation, the 2-norm of the deviations over sqrt(n), by the deviation bound plus its own
rounding on both sides, 2 (gamma_n + 2u) std. That is tau, computed per call from the
reference's semitone values. Tie: the reference's unrounded value within tau of a
``round(..., 2)`` boundary, where the published value may differ by one step of 0.01.

Measured on macOS arm64 (NumPy 2.4.4): 48 logs, 3,092 ``add`` calls (2,109 voiced, 94
prior overrides, 594 that expired a frame) and 3,092 ``rolling_metrics`` calls (642
``insufficient_voiced_frames``; labels 1,112 high, 1,209 moderate, 129 low); every exact
field and every ``rolling_frame_count`` agrees. The analyzer always has a pitch
estimate, so ``warming_up`` comes from the edge cases only. ``std_dev_semitones``: 2,450
values over 3 to 87 voiced frames; the unrounded value differs on 36, by at most
4.4e-16, 2.0% of tau (tau from 9.0e-18 to 1.2e-13); the closest to a rounding boundary
is 8.8e-6 away, so 0 ties and every published value agrees.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import ENABLED_METRICS, octave_streams
from tests.test_rust_core.foundation_frames import chunk_timestamps, streams
from vocal_analyzer.realtime import analyzer, rolling_stats
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimeRollingMetrics
from vocal_analyzer.realtime.pitch import PitchEstimate

U = 2.0**-53
EXACT_FIELDS = (
    "window_duration_s",
    "confidence",
    "reasons",
    "median_f0_hz",
    "p5_f0_hz",
    "p25_f0_hz",
    "p75_f0_hz",
    "p95_f0_hz",
    "iqr_f0_hz",
    "pitch_dynamism_quotient",
    "percentage_voiced",
)


def _gamma(n: int) -> float:
    return n * U / (1 - n * U)


@dataclass(frozen=True)
class SemitoneTrace:
    """The reference's unrounded ``std_dev_semitones``, its tolerance and its tie."""

    voiced_f0: tuple[float, ...]
    value: float
    tolerance: float
    tie: bool


def _semitone_trace(voiced_f0: list[float]) -> SemitoneTrace:
    values = np.asarray(voiced_f0, dtype=np.float64)
    value = rolling_stats._std_dev_semitones(values)
    semitones = 12 * np.log2(values / float(np.median(values)))
    n = len(semitones)
    per_value = 8 * U * float(np.max(np.abs(semitones)))
    mean_bound = per_value + 2 * _gamma(n) * float(np.sum(np.abs(semitones))) / n
    largest_deviation = float(np.max(np.abs(semitones - np.mean(semitones))))
    deviation_bound = per_value + mean_bound + 2 * U * largest_deviation
    tolerance = deviation_bound + 2 * (_gamma(n) + 2 * U) * value
    boundary = (math.floor(value * 100) + 0.5) / 100
    tie = abs(value - boundary) <= tolerance + 2 * U * value
    return SemitoneTrace(tuple(voiced_f0), value, tolerance, tie)


@dataclass
class StatsLog:
    stream: str
    window_duration_s: float
    min_voiced_frames: int
    events: list[tuple[Any, ...]] = field(default_factory=list)


def _recording_stats(logs: list[StatsLog], stream: str) -> type[rolling_stats.RollingPitchStats]:
    class RecordingStats(rolling_stats.RollingPitchStats):
        def __init__(self, *, window_duration_s: float, min_voiced_frames: int = 3) -> None:
            super().__init__(
                window_duration_s=window_duration_s, min_voiced_frames=min_voiced_frames
            )
            self.log = StatsLog(stream, window_duration_s, min_voiced_frames)
            logs.append(self.log)

        def add(self, timestamp_s: float, estimate: PitchEstimate) -> None:
            super().add(timestamp_s, estimate)
            self.log.events.append(("add", timestamp_s, estimate, self.rolling_frame_count))

        def rolling_metrics(self) -> RealtimeRollingMetrics:
            result = super().rolling_metrics()
            voiced_f0 = [
                frame.f0_hz
                for frame in self._frames
                if not frame.ambiguous and frame.voiced and frame.f0_hz is not None
            ]
            trace = _semitone_trace(voiced_f0) if result.std_dev_semitones is not None else None
            self.log.events.append(("rolling_metrics", result, trace))
            return result

    return RecordingStats


@cache
def recorded_logs() -> tuple[StatsLog, ...]:
    logs: list[StatsLog] = []
    for stream in [*streams(), *octave_streams()]:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(analyzer, "RollingPitchStats", _recording_stats(logs, stream.name))
            config = RealtimeConfig(
                sample_rate_hz=stream.sample_rate_hz, enabled_metrics=ENABLED_METRICS
            )
            live = analyzer.StreamingAnalyzer(config)
            for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
                live.accept_samples(
                    chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
                )
    return tuple(logs)


def _assert_metrics_match(
    expected: RealtimeRollingMetrics, actual: Any, trace: SemitoneTrace | None, context: Any
) -> None:
    for name in EXACT_FIELDS:
        value = getattr(expected, name)
        assert getattr(actual, name) == (list(value) if name == "reasons" else value), (
            name,
            context,
        )
    if trace is None:
        assert actual.std_dev_semitones == expected.std_dev_semitones is None, context
        return
    unrounded = vocal_analyzer_core.std_dev_semitones(np.asarray(trace.voiced_f0))
    assert abs(unrounded - trace.value) <= trace.tolerance, context
    if trace.tie:
        assert abs(actual.std_dev_semitones - expected.std_dev_semitones) <= 0.01 + 1e-12, context
    else:
        assert actual.std_dev_semitones == expected.std_dev_semitones, context


def test_rolling_stats_match_every_call_the_analyzer_makes() -> None:
    logs = recorded_logs()
    assert len(logs) == 48
    reasons: Counter[str] = Counter()
    for log in logs:
        rust = vocal_analyzer_core.RollingPitchStats(
            window_duration_s=log.window_duration_s, min_voiced_frames=log.min_voiced_frames
        )
        for index, event in enumerate(log.events):
            context = (log.stream, index)
            if event[0] == "add":
                _, timestamp_s, estimate, frame_count = event
                rust.add(timestamp_s, estimate)
                assert rust.rolling_frame_count == frame_count, context
            else:
                _, expected, trace = event
                reasons.update(expected.reasons)
                reasons[expected.confidence] += 1
                _assert_metrics_match(expected, rust.rolling_metrics(), trace, context)
    assert {
        "insufficient_voiced_frames",
        "trailing_window",
        "high",
        "moderate",
        "low",
    } <= set(reasons), reasons


def _estimate(
    f0_hz: float | None,
    *,
    confidence: float = 0.9,
    voiced: bool = True,
    prior_override: bool = False,
    window_duration_s: float = 0.08,
) -> PitchEstimate:
    return PitchEstimate(
        f0_hz=f0_hz,
        confidence=confidence,
        voiced=voiced,
        window_duration_s=window_duration_s,
        prior_override=prior_override,
    )


EDGE_SEQUENCES = {
    "expiry at exactly the window edge": [(0.0, _estimate(200.0)), (2.0, _estimate(210.0))],
    "expiry past the window edge": [(0.0, _estimate(200.0)), (2.0001, _estimate(210.0))],
    "overrides leave the distribution": [
        (0.02 * i, _estimate(200.0 + i, prior_override=i % 2 == 0)) for i in range(8)
    ],
    "voiced frames without F0": [(0.02 * i, _estimate(None)) for i in range(5)],
    "unvoiced F0 is dropped": [(0.02 * i, _estimate(220.0, voiced=False)) for i in range(5)],
    "rounding ties": [(0.02 * i, _estimate(f0)) for i, f0 in enumerate((100.25, 100.35, 100.45))],
    "low confidence": [(0.02 * i, _estimate(180.0, confidence=0.3)) for i in range(4)],
    "at the label thresholds": [
        (0.02 * i, _estimate(180.0 + i, confidence=0.70, voiced=i < 3)) for i in range(4)
    ],
}


@pytest.mark.parametrize("events", EDGE_SEQUENCES.values(), ids=EDGE_SEQUENCES.keys())
def test_edge_sequences_match_the_reference(events: list[tuple[float, PitchEstimate]]) -> None:
    reference = rolling_stats.RollingPitchStats(window_duration_s=2.0)
    rust = vocal_analyzer_core.RollingPitchStats(window_duration_s=2.0)
    for timestamp_s, estimate in events:
        reference.add(timestamp_s, estimate)
        rust.add(timestamp_s, estimate)
        assert rust.rolling_frame_count == reference.rolling_frame_count
        expected = reference.rolling_metrics()
        voiced_f0 = [
            frame.f0_hz
            for frame in reference._frames
            if not frame.ambiguous and frame.voiced and frame.f0_hz is not None
        ]
        trace = _semitone_trace(voiced_f0) if expected.std_dev_semitones is not None else None
        _assert_metrics_match(expected, rust.rolling_metrics(), trace, timestamp_s)


def test_an_empty_window_is_warming_up_in_both() -> None:
    reference = rolling_stats.RollingPitchStats(window_duration_s=2.0).rolling_metrics()
    rust = vocal_analyzer_core.RollingPitchStats(window_duration_s=2.0).rolling_metrics()
    assert reference.reasons == ("warming_up",)
    _assert_metrics_match(reference, rust, None, "empty")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"window_duration_s": 0.0}, "window_duration_s must be finite and positive"),
        ({"window_duration_s": math.inf}, "window_duration_s must be finite and positive"),
        (
            {"window_duration_s": 2.0, "min_voiced_frames": 0},
            "min_voiced_frames must be a positive integer",
        ),
    ],
)
def test_invalid_construction_raises_the_reference_error(
    kwargs: dict[str, float], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        rolling_stats.RollingPitchStats(**kwargs)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=message):
        vocal_analyzer_core.RollingPitchStats(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("timestamp_s", "estimate", "message"),
    [
        (-0.1, _estimate(200.0), "timestamp_s must be finite and non-negative"),
        (math.nan, _estimate(200.0), "timestamp_s must be finite and non-negative"),
        (0.5, _estimate(200.0, confidence=1.5), "confidence must be between 0.0 and 1.0"),
        (0.5, _estimate(200.0, window_duration_s=0.0), "window_duration_s must be finite"),
        (0.5, _estimate(-200.0), "f0_hz must be finite and positive"),
        (0.5, _estimate(math.inf), "f0_hz must be finite and positive"),
        (0.0, _estimate(200.0), "timestamp_s must be monotonic"),
    ],
)
def test_invalid_frames_raise_the_reference_error(
    timestamp_s: float, estimate: PitchEstimate, message: str
) -> None:
    reference = rolling_stats.RollingPitchStats(window_duration_s=2.0)
    rust = vocal_analyzer_core.RollingPitchStats(window_duration_s=2.0)
    reference.add(0.1, _estimate(200.0))
    rust.add(0.1, _estimate(200.0))
    with pytest.raises(ValueError, match=message):
        reference.add(timestamp_s, estimate)
    with pytest.raises(ValueError, match=message):
        rust.add(timestamp_s, estimate)
    assert rust.rolling_frame_count == reference.rolling_frame_count == 1
