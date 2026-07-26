"""Tests for realtime rolling pitch summaries."""

import pytest

from vocal_analyzer.realtime.pitch import PitchEstimate
from vocal_analyzer.realtime.rolling_stats import RollingPitchStats


def _voiced(
    f0_hz: float,
    *,
    confidence: float = 0.9,
    prior_override: bool = False,
) -> PitchEstimate:
    return PitchEstimate(
        f0_hz=f0_hz,
        confidence=confidence,
        voiced=True,
        window_duration_s=0.080,
        prior_override=prior_override,
    )


def _unvoiced(*, confidence: float = 0.0) -> PitchEstimate:
    return PitchEstimate(
        f0_hz=None,
        confidence=confidence,
        voiced=False,
        window_duration_s=0.080,
    )


def test_empty_window_returns_warming_up_state() -> None:
    stats = RollingPitchStats(window_duration_s=1.0)

    metrics = stats.rolling_metrics()

    assert metrics.confidence == "unavailable"
    assert metrics.reasons == ("warming_up",)
    assert metrics.median_f0_hz is None
    assert metrics.percentage_voiced is None


def test_unvoiced_window_returns_unavailable_with_percentage_voiced() -> None:
    stats = RollingPitchStats(window_duration_s=1.0)
    stats.add(0.0, _unvoiced())
    stats.add(0.02, _unvoiced())

    metrics = stats.rolling_metrics()

    assert metrics.confidence == "unavailable"
    assert metrics.reasons == ("insufficient_voiced_frames",)
    assert metrics.percentage_voiced == 0.0
    assert metrics.median_f0_hz is None


def test_rolling_results_match_deterministic_pitch_distribution() -> None:
    stats = RollingPitchStats(window_duration_s=1.0)
    for index, f0_hz in enumerate([100.0, 120.0, 140.0, 160.0, 180.0]):
        stats.add(index * 0.02, _voiced(f0_hz))

    metrics = stats.rolling_metrics()

    assert metrics.confidence == "high"
    assert metrics.reasons == ("trailing_window",)
    assert metrics.median_f0_hz == 140.0
    assert metrics.p5_f0_hz == 104.0
    assert metrics.p25_f0_hz == 120.0
    assert metrics.p75_f0_hz == 160.0
    assert metrics.p95_f0_hz == 176.0
    assert metrics.iqr_f0_hz == 40.0
    assert metrics.std_dev_semitones == 3.6
    assert metrics.pitch_dynamism_quotient == 0.202
    assert metrics.percentage_voiced == 1.0


def test_rolling_window_expires_frames_outside_the_trailing_window() -> None:
    stats = RollingPitchStats(window_duration_s=0.10, min_voiced_frames=2)
    stats.add(0.00, _voiced(100.0))
    stats.add(0.05, _voiced(200.0))
    stats.add(0.15, _voiced(300.0))

    rolling = stats.rolling_metrics()

    # The 0.00 frame has fallen out of the 0.10s trailing window.
    assert stats.rolling_frame_count == 2
    assert rolling.median_f0_hz == 250.0
    assert rolling.p5_f0_hz == 205.0


def test_mixed_voicing_reports_percentage_voiced_and_confidence_label() -> None:
    stats = RollingPitchStats(window_duration_s=1.0, min_voiced_frames=2)
    stats.add(0.00, _voiced(180.0, confidence=0.5))
    stats.add(0.02, _unvoiced(confidence=0.2))
    stats.add(0.04, _voiced(220.0, confidence=0.5))

    metrics = stats.rolling_metrics()

    assert metrics.confidence == "low"
    assert metrics.reasons == ("trailing_window",)
    assert metrics.median_f0_hz == 200.0
    assert metrics.percentage_voiced == 0.667


def test_prior_override_frames_are_excluded_from_rolling_pitch() -> None:
    stats = RollingPitchStats(window_duration_s=1.0, min_voiced_frames=2)
    stats.add(0.00, _voiced(170.0))
    stats.add(0.02, _voiced(340.0, prior_override=True))
    stats.add(0.04, _voiced(180.0))

    metrics = stats.rolling_metrics()

    assert stats.rolling_frame_count == 3
    assert metrics.median_f0_hz == 175.0
    assert metrics.percentage_voiced == 1.0


def test_prior_override_voicing_still_counts_as_acoustic_voicing() -> None:
    stats = RollingPitchStats(window_duration_s=1.0, min_voiced_frames=2)
    stats.add(0.00, _voiced(340.0, prior_override=True))
    stats.add(0.02, _unvoiced())

    metrics = stats.rolling_metrics()

    assert metrics.median_f0_hz is None
    assert metrics.percentage_voiced == 0.5


def test_ambiguous_voicing_can_count_without_exposing_an_uncorroborated_f0() -> None:
    stats = RollingPitchStats(window_duration_s=1.0, min_voiced_frames=2)
    stats.add(0.00, PitchEstimate(None, 0.6, True, 0.080, prior_override=True))
    stats.add(0.02, _unvoiced())

    metrics = stats.rolling_metrics()

    assert metrics.median_f0_hz is None
    assert metrics.percentage_voiced == 0.5


def test_prior_override_frames_do_not_inflate_pitch_confidence() -> None:
    stats = RollingPitchStats(window_duration_s=1.0, min_voiced_frames=3)
    for index, f0_hz in enumerate((170.0, 175.0, 180.0)):
        stats.add(index * 0.02, _voiced(f0_hz, confidence=0.6))
    for index in range(3, 13):
        stats.add(index * 0.02, _voiced(340.0, confidence=1.0, prior_override=True))

    metrics = stats.rolling_metrics()

    assert metrics.median_f0_hz == 175.0
    assert metrics.percentage_voiced == 1.0
    assert metrics.confidence == "low"


def test_rejects_invalid_tracker_configuration() -> None:
    with pytest.raises(ValueError, match="window_duration_s"):
        RollingPitchStats(window_duration_s=0.0)
    with pytest.raises(ValueError, match="min_voiced_frames"):
        RollingPitchStats(window_duration_s=1.0, min_voiced_frames=0)
    with pytest.raises(ValueError, match="min_voiced_frames"):
        RollingPitchStats(window_duration_s=1.0, min_voiced_frames=True)
    with pytest.raises(ValueError, match="min_voiced_frames"):
        RollingPitchStats(window_duration_s=1.0, min_voiced_frames=2.5)


def test_rejects_invalid_or_non_monotonic_frames() -> None:
    stats = RollingPitchStats(window_duration_s=1.0)
    stats.add(0.02, _voiced(180.0))

    with pytest.raises(ValueError, match="monotonic"):
        stats.add(0.01, _voiced(190.0))
    with pytest.raises(ValueError, match="f0_hz"):
        stats.add(0.03, PitchEstimate(float("nan"), 0.9, True, 0.080))
    with pytest.raises(ValueError, match="confidence"):
        stats.add(0.03, PitchEstimate(180.0, 1.5, True, 0.080))
    with pytest.raises(ValueError, match="window_duration_s"):
        stats.add(0.03, PitchEstimate(180.0, 0.9, True, 0.0))
