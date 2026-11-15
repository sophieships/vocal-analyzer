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

Unrounded: ``rolling_metrics_unrounded`` returns the Rust operands of the reference's
roundings, which ``rolling_metrics`` rounds in one place. A trace re-derives the
reference's operands in its order and checks that they round to its published values;
each Rust operand of an exact field equals the trace's, ``std_dev_semitones`` lies within
tau of it, and rounding it gives the reference's published value away from ties.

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
ROUNDED_EXACT_FIELDS = {
    "median_f0_hz": 1,
    "p5_f0_hz": 1,
    "p25_f0_hz": 1,
    "p75_f0_hz": 1,
    "p95_f0_hz": 1,
    "iqr_f0_hz": 1,
    "pitch_dynamism_quotient": 3,
    "percentage_voiced": 3,
}
EXACT_FIELDS = ("window_duration_s", "confidence", "reasons", *ROUNDED_EXACT_FIELDS)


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


@dataclass(frozen=True)
class RollingTrace:
    """The operands the reference rounds into its published floats.

    ``exact`` holds the fields whose operands agree bit for bit, ``semitones`` the
    ``std_dev_semitones`` operand and its tolerance (``None`` where the reference publishes
    no distribution).
    """

    exact: dict[str, float | None]
    semitones: SemitoneTrace | None


def _rolling_trace(frames: tuple[Any, ...], min_voiced_frames: int) -> RollingTrace:
    """Re-derive ``_summarize_frames``'s unrounded operands in the reference's order."""
    exact: dict[str, float | None] = dict.fromkeys(ROUNDED_EXACT_FIELDS)
    if not frames:
        return RollingTrace(exact, None)
    voiced_f0 = [
        frame.f0_hz
        for frame in frames
        if not frame.ambiguous and frame.voiced and frame.f0_hz is not None
    ]
    exact["percentage_voiced"] = sum(frame.voiced for frame in frames) / len(frames)
    if len(voiced_f0) < min_voiced_frames:
        return RollingTrace(exact, None)
    values = np.asarray(voiced_f0, dtype=np.float64)
    p5, p25, median, p75, p95 = (float(v) for v in np.percentile(values, [5, 25, 50, 75, 95]))
    pitch_mean = float(np.mean(values))
    pitch_std = float(np.std(values))
    exact.update(
        median_f0_hz=median,
        p5_f0_hz=p5,
        p25_f0_hz=p25,
        p75_f0_hz=p75,
        p95_f0_hz=p95,
        iqr_f0_hz=p75 - p25,
        pitch_dynamism_quotient=pitch_std / pitch_mean if pitch_mean > 0 else None,
    )
    return RollingTrace(exact, _semitone_trace(voiced_f0))


def _checked_trace(stats: rolling_stats.RollingPitchStats, expected: Any) -> RollingTrace:
    """The trace of ``stats``' window, after checking it rounds to the reference's output."""
    trace = _rolling_trace(tuple(stats._frames), stats.min_voiced_frames)
    for name, digits in ROUNDED_EXACT_FIELDS.items():
        operand = trace.exact[name]
        assert (None if operand is None else round(operand, digits)) == getattr(expected, name)
    if trace.semitones is None:
        assert expected.std_dev_semitones is None
    else:
        assert round(trace.semitones.value, 2) == expected.std_dev_semitones
    return trace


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
            self.log.events.append(("rolling_metrics", result, _checked_trace(self, result)))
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
    expected: RealtimeRollingMetrics, rust: Any, trace: RollingTrace, context: Any
) -> None:
    """Compare Rust's unrounded operands with the trace, then its published metrics."""
    actual = rust.rolling_metrics()
    unrounded = rust.rolling_metrics_unrounded()
    for name in EXACT_FIELDS:
        assert getattr(actual, name) == getattr(expected, name), (name, context)
    for name, operand in trace.exact.items():
        assert getattr(unrounded, name) == operand, (name, context)
    semitones = trace.semitones
    if semitones is None:
        assert actual.std_dev_semitones is unrounded.std_dev_semitones is None, context
        assert expected.std_dev_semitones is None, context
        return
    assert abs(unrounded.std_dev_semitones - semitones.value) <= semitones.tolerance, context
    if semitones.tie:
        assert abs(actual.std_dev_semitones - expected.std_dev_semitones) <= 0.01 + 1e-12, context
    else:
        assert round(unrounded.std_dev_semitones, 2) == expected.std_dev_semitones, context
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
                _assert_metrics_match(expected, rust, trace, context)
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
        _assert_metrics_match(expected, rust, _checked_trace(reference, expected), timestamp_s)


def test_an_empty_window_is_warming_up_in_both() -> None:
    reference = rolling_stats.RollingPitchStats(window_duration_s=2.0)
    rust = vocal_analyzer_core.RollingPitchStats(window_duration_s=2.0)
    expected = reference.rolling_metrics()
    assert expected.reasons == ("warming_up",)
    _assert_metrics_match(expected, rust, _checked_trace(reference, expected), "empty")


def test_an_exact_decimal_tie_rounds_half_to_even() -> None:
    """A window whose semitone deviation is exactly 2.625, which rounds to 2.62.

    The F0 values are 200 Hz times powers of two (2 at 100 Hz, 995 at 200 Hz, 20 at
    400 Hz, 7 at 800 Hz), so the median is 200 Hz, every ``log2`` is an integer and
    every later operation is exact on both sides: the semitone values are -12, 0, 12 and
    24, their mean is 12 * 32 / 1024 = 0.375, and the deviation is
    12 * sqrt(1024 * 50 - 32^2) / 1024 = 12 * 224 / 1024 = 2.625. Python's ``round``
    takes the exact tie to the even 2.62; scaling by 100 and rounding half away from zero
    would publish 2.63. An exact tie needs
    a window this long: 12 * sqrt(n * sum(k^2) - sum(k)^2) / n is an odd multiple of 1/8
    only when n is a multiple of 512, far above the 87 voiced frames the analyzer's
    window holds on the replay set, so no recorded call can produce one.
    """
    f0_hz = [100.0] * 2 + [200.0] * 995 + [400.0] * 20 + [800.0] * 7
    reference = rolling_stats.RollingPitchStats(window_duration_s=30.0)
    rust = vocal_analyzer_core.RollingPitchStats(window_duration_s=30.0)
    for index, f0 in enumerate(f0_hz):
        reference.add(0.02 * index, _estimate(f0))
        rust.add(0.02 * index, _estimate(f0))
    assert rust.rolling_metrics_unrounded().std_dev_semitones == 2.625
    assert rust.rolling_metrics().std_dev_semitones == 2.62
    assert reference.rolling_metrics().std_dev_semitones == 2.62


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
