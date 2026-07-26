"""Tests for realtime streaming sibilant accumulation."""

import pytest

from tests.helpers.streaming_audio import fricative_like_noise
from vocal_analyzer.engine.sibilants import (
    FRAME_DURATION_S,
    HOP_DURATION_S,
    SibilantCandidateFrame,
)
from vocal_analyzer.realtime.sibilants import StreamingSibilantAccumulator


def _candidate(start: float, *, end: float | None = None) -> SibilantCandidateFrame:
    resolved_end = start + FRAME_DURATION_S if end is None else end
    return SibilantCandidateFrame(
        start_time=start,
        end_time=resolved_end,
        center_time=(start + resolved_end) / 2.0,
        center_of_gravity_hz=6_500.0,
        spread_hz=700.0,
        skewness=0.1,
        kurtosis=2.5,
        high_band_ratio=0.8,
        high_band_db_relative=-3.0,
        zero_crossing_rate=6_000.0,
    )


def _accumulator_with_segments(segment_count: int) -> StreamingSibilantAccumulator:
    """Feed ``segment_count`` distinct sibilant segments into a fresh accumulator.

    Each segment is a run of hop-spaced candidate frames long enough to clear
    ``MIN_SEGMENT_DURATION_S``; consecutive segments are separated by a gap
    wider than ``MAX_SEGMENT_GAP_S`` so they do not merge. The window is large
    enough that nothing expires before ``metrics()`` is read.
    """
    accumulator = StreamingSibilantAccumulator(
        sample_rate_hz=44_100,
        window_duration_s=10.0,
    )
    start = 0.0
    for _ in range(segment_count):
        for _ in range(6):
            accumulator.add_candidate(_candidate(start))
            start = round(start + HOP_DURATION_S, 6)
        start = round(start + 0.05, 6)  # break the segment with a wide gap
    return accumulator


def test_segment_boundaries_are_stable_across_packet_splits() -> None:
    candidates = [_candidate(start) for start in (0.00, 0.01, 0.02, 0.03)]
    one_packet = StreamingSibilantAccumulator(sample_rate_hz=44_100)
    split_packet = StreamingSibilantAccumulator(sample_rate_hz=44_100)

    for candidate in candidates:
        one_packet.add_candidate(candidate)
    for candidate in candidates[:2]:
        split_packet.add_candidate(candidate)
    for candidate in candidates[2:]:
        split_packet.add_candidate(candidate)

    assert split_packet.metrics() == one_packet.metrics()
    assert split_packet.metrics().segment_count == 1
    assert split_packet.metrics().total_duration_s == pytest.approx(0.055)


@pytest.mark.parametrize(
    ("segment_count", "expected_confidence"),
    [(1, "low"), (2, "low"), (3, "moderate"), (4, "moderate")],
)
def test_confidence_promotes_to_moderate_at_three_segments(
    segment_count: int,
    expected_confidence: str,
) -> None:
    """Pin the documented segment_count >= 3 -> "moderate" boundary."""
    metrics = _accumulator_with_segments(segment_count).metrics()

    assert metrics.segment_count == segment_count
    assert metrics.confidence == expected_confidence
    assert metrics.reasons == ("trailing_window",)


def test_fresh_accumulator_reports_warming_up_unavailable_reason() -> None:
    accumulator = StreamingSibilantAccumulator(sample_rate_hz=44_100)

    metrics = accumulator.metrics()

    assert metrics.confidence == "unavailable"
    assert metrics.reasons == ("warming_up",)
    assert metrics.segment_count == 0
    assert metrics.total_duration_s == 0.0


def test_no_candidate_window_returns_unavailable_reason() -> None:
    accumulator = StreamingSibilantAccumulator(sample_rate_hz=44_100)

    accumulator.add_decision(start_time_s=0.0, end_time_s=0.025, candidate=None)

    metrics = accumulator.metrics()
    assert metrics.confidence == "unavailable"
    assert metrics.reasons == ("insufficient_signal",)
    assert metrics.segment_count == 0
    assert metrics.total_duration_s == 0.0


def test_metrics_expire_once_the_window_advances_past_all_candidates() -> None:
    accumulator = _accumulator_with_segments(1)
    assert accumulator.metrics().segment_count >= 1

    expired_start = 11.0
    accumulator.add_decision(
        start_time_s=expired_start,
        end_time_s=expired_start + FRAME_DURATION_S,
        candidate=None,
    )

    assert accumulator.metrics().confidence == "unavailable"


def test_low_sample_rate_returns_explicit_unavailable_reason() -> None:
    accumulator = StreamingSibilantAccumulator(sample_rate_hz=12_000)

    accumulator.add_decision(start_time_s=0.0, end_time_s=0.025, candidate=None)

    metrics = accumulator.metrics()
    assert metrics.confidence == "unavailable"
    assert metrics.reasons == ("insufficient_signal",)


def test_streaming_classifier_applies_trailing_peak_attenuation_gate() -> None:
    sample_rate_hz = 44_100
    fixture = fricative_like_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=FRAME_DURATION_S,
        amplitude=0.4,
    )
    accumulator = StreamingSibilantAccumulator(
        sample_rate_hz=sample_rate_hz,
        window_duration_s=1.0,
    )

    loud = accumulator.add_samples(fixture.samples, start_time_s=0.0)
    assert loud is not None

    # A fresh accumulator self-peaks and accepts this spectral shape, but the
    # streaming path must compare it with the loud frame still in-window.
    quiet_samples = fixture.samples * 0.001
    fresh = StreamingSibilantAccumulator(
        sample_rate_hz=sample_rate_hz,
        window_duration_s=1.0,
    )
    assert fresh.add_samples(quiet_samples, start_time_s=loud.end_time) is not None
    assert (
        accumulator.add_samples(
            quiet_samples,
            start_time_s=loud.end_time,
        )
        is None
    )


def test_streaming_classifier_vetoes_a_voiced_frame() -> None:
    sample_rate_hz = 44_100
    fixture = fricative_like_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=FRAME_DURATION_S,
        amplitude=0.4,
    )
    accumulator = StreamingSibilantAccumulator(sample_rate_hz=sample_rate_hz)

    candidate = accumulator.add_samples(
        fixture.samples,
        start_time_s=0.0,
        is_voiced=True,
    )

    assert candidate is None


def test_add_samples_rejects_bad_timing_before_mutating_peak_state() -> None:
    sample_rate_hz = 44_100
    fixture = fricative_like_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=FRAME_DURATION_S,
        amplitude=0.4,
    )
    accumulator = StreamingSibilantAccumulator(sample_rate_hz=sample_rate_hz)
    first = accumulator.add_samples(fixture.samples, start_time_s=1.0)
    assert first is not None

    with pytest.raises(ValueError, match="monotonic"):
        accumulator.add_samples(fixture.samples * 1_000.0, start_time_s=0.5)

    next_candidate = accumulator.add_samples(
        fixture.samples,
        start_time_s=first.end_time,
    )
    assert next_candidate is not None


def test_accumulator_rejects_invalid_or_non_monotonic_decisions() -> None:
    accumulator = StreamingSibilantAccumulator(sample_rate_hz=44_100)
    accumulator.add_decision(start_time_s=0.02, end_time_s=0.045, candidate=None)

    with pytest.raises(ValueError, match="monotonic"):
        accumulator.add_decision(start_time_s=0.01, end_time_s=0.035, candidate=None)
    with pytest.raises(ValueError, match="greater"):
        accumulator.add_decision(start_time_s=0.05, end_time_s=0.05, candidate=None)
    with pytest.raises(ValueError, match="candidate start_time"):
        accumulator.add_decision(
            start_time_s=0.05,
            end_time_s=0.075,
            candidate=_candidate(0.06, end=0.075),
        )
