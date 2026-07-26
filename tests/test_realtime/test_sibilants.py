"""Tests for realtime streaming sibilant accumulation."""

import numpy as np
import parselmouth
import pytest

from tests.helpers.streaming_audio import fricative_like_noise
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.sibilants import (
    FRAME_DURATION_S,
    HOP_DURATION_S,
    SibilantCandidateFrame,
    build_sibilant_frame_view,
    decide_sibilant_candidate_frame,
    extract_sibilant_moments,
)
from vocal_analyzer.realtime.sibilants import (
    StreamingSibilantAccumulator,
    sibilant_candidate_from_samples,
)


def _voiced_info() -> VoicedFrameInfo:
    return VoicedFrameInfo(
        voiced_times=np.array([]),
        voiced_mask=np.array([], dtype=bool),
        total_frames=0,
    )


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


def _stream_fricative_metrics():
    fixture = fricative_like_noise(sample_rate_hz=44_100, duration_s=0.3, amplitude=0.4)
    sample_rate_hz = fixture.sample_rate_hz
    frame_size = round(FRAME_DURATION_S * sample_rate_hz)
    hop_size = round(HOP_DURATION_S * sample_rate_hz)
    views = []
    for start in range(0, len(fixture.samples) - frame_size + 1, hop_size):
        frame = fixture.samples[start : start + frame_size]
        view = build_sibilant_frame_view(
            frame.astype(np.float64),
            float(sample_rate_hz),
            start_time_s=start / sample_rate_hz,
        )
        if view is not None:
            views.append(view)
    peak_high_power = max(view.high_power for view in views)

    accumulator = StreamingSibilantAccumulator(
        sample_rate_hz=sample_rate_hz,
        window_duration_s=1.0,
    )
    for view in views:
        candidate = decide_sibilant_candidate_frame(
            view,
            peak_high_power=peak_high_power,
            voiced_times=np.array([]),
        )
        accumulator.add_decision(
            start_time_s=view.start_time,
            end_time_s=view.end_time,
            candidate=candidate,
        )

    sound = parselmouth.Sound(
        fixture.samples.astype(float),
        sampling_frequency=sample_rate_hz,
    )
    batch = extract_sibilant_moments(sound, _voiced_info())
    assert batch is not None
    return accumulator.metrics(), batch


def test_streaming_aggregate_is_close_to_batch_on_fricative_fixture() -> None:
    metrics, batch = _stream_fricative_metrics()

    assert metrics.confidence == "low"
    assert metrics.reasons == ("trailing_window",)
    assert metrics.segment_count == batch.segment_count
    assert metrics.total_duration_s == pytest.approx(batch.total_duration_s, abs=0.001)
    assert metrics.center_of_gravity_hz == pytest.approx(batch.center_of_gravity_hz, abs=0.1)
    assert metrics.spread_hz == pytest.approx(batch.spread_hz, abs=0.1)
    assert metrics.skewness == pytest.approx(batch.skewness, abs=0.001)
    assert metrics.kurtosis == pytest.approx(batch.kurtosis, abs=0.001)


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


def test_metrics_reuses_cached_segment_aggregate_until_candidates_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vocal_analyzer.realtime.sibilants as sibilants_module

    accumulator = _accumulator_with_segments(1)
    calls = 0
    original = sibilants_module.form_sibilant_segments

    def count_segment_rebuilds(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(sibilants_module, "form_sibilant_segments", count_segment_rebuilds)

    first = accumulator.metrics()
    assert accumulator.metrics() is first
    assert calls == 1

    # A non-candidate frame advances time without changing aggregate inputs.
    next_start = 1.0
    accumulator.add_decision(
        start_time_s=next_start,
        end_time_s=next_start + FRAME_DURATION_S,
        candidate=None,
    )
    assert accumulator.metrics() is first
    assert calls == 1

    # Once advancing time expires the cached candidates, the aggregate must be
    # rebuilt and report that the window no longer contains enough signal.
    expired_start = 11.0
    accumulator.add_decision(
        start_time_s=expired_start,
        end_time_s=expired_start + FRAME_DURATION_S,
        candidate=None,
    )
    expired = accumulator.metrics()
    assert calls == 2
    assert expired.confidence == "unavailable"


def test_low_sample_rate_returns_explicit_unavailable_reason() -> None:
    accumulator = StreamingSibilantAccumulator(sample_rate_hz=12_000)

    accumulator.add_decision(start_time_s=0.0, end_time_s=0.025, candidate=None)

    metrics = accumulator.metrics()
    assert metrics.confidence == "unavailable"
    assert metrics.reasons == ("insufficient_signal",)


def test_raw_frame_candidate_helper_rejects_low_rate_and_accepts_frication() -> None:
    sample_rate_hz = 44_100
    fixture = fricative_like_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=FRAME_DURATION_S,
        amplitude=0.4,
    )

    assert (
        sibilant_candidate_from_samples(
            fixture.samples,
            sample_rate_hz=12_000,
            start_time_s=0.0,
        )
        is None
    )
    candidate = sibilant_candidate_from_samples(
        fixture.samples,
        sample_rate_hz=sample_rate_hz,
        start_time_s=0.0,
    )
    assert candidate is not None
    assert candidate.center_of_gravity_hz > 4_500.0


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

    # Isolated classification self-peaks and accepts this spectral shape, but
    # the streaming path must compare it with the loud frame still in-window.
    quiet_samples = fixture.samples * 0.001
    assert (
        sibilant_candidate_from_samples(
            quiet_samples,
            sample_rate_hz=sample_rate_hz,
            start_time_s=loud.end_time,
        )
        is not None
    )
    assert (
        accumulator.add_samples(
            quiet_samples,
            start_time_s=loud.end_time,
        )
        is None
    )


def test_streaming_classifier_rejects_frame_near_live_voicing() -> None:
    sample_rate_hz = 44_100
    fixture = fricative_like_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=FRAME_DURATION_S,
        amplitude=0.4,
    )
    accumulator = StreamingSibilantAccumulator(sample_rate_hz=sample_rate_hz)
    frame_center_s = len(fixture.samples) / sample_rate_hz / 2.0

    candidate = accumulator.add_samples(
        fixture.samples,
        start_time_s=0.0,
        voiced_times=np.array([frame_center_s]),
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
