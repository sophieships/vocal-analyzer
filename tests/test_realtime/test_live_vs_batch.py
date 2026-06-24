"""Calibration checks comparing live previews with batch analysis."""

import numpy as np
import parselmouth
import pytest

from tests.helpers.streaming_audio import chunk_20ms, fricative_like_noise, vowel_like_harmonic
from vocal_analyzer.engine.pitch import (
    VoicedFrameInfo,
    extract_pitch_frame_track,
    summarize_pitch_frame_track,
)
from vocal_analyzer.engine.sibilants import (
    FRAME_DURATION_S,
    HOP_DURATION_S,
    build_sibilant_frame_view,
    decide_sibilant_candidate_frame,
    extract_sibilant_moments,
)
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.resonance import estimate_live_resonance
from vocal_analyzer.realtime.sibilants import StreamingSibilantAccumulator


def _sound(samples: np.ndarray, sample_rate_hz: int) -> parselmouth.Sound:
    return parselmouth.Sound(samples.astype(float), sampling_frequency=sample_rate_hz)


def _empty_voiced_info() -> VoicedFrameInfo:
    return VoicedFrameInfo(
        voiced_times=np.array([]),
        voiced_mask=np.array([], dtype=bool),
        total_frames=0,
    )


def test_live_pitch_distribution_tracks_batch_pitch_on_vowel_fixture() -> None:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.600,
    )
    sound = _sound(fixture.samples, fixture.sample_rate_hz)
    batch_pitch, _voicing = summarize_pitch_frame_track(
        extract_pitch_frame_track(sound, adaptive=False, time_step=0.020)
    )
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=fixture.sample_rate_hz,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
            rolling_window_s=0.500,
        )
    )

    packets = []
    cursor = 0
    for chunk in chunk_20ms(fixture.samples, fixture.sample_rate_hz):
        packets.extend(
            analyzer.accept_samples(
                chunk,
                sample_rate_hz=fixture.sample_rate_hz,
                timestamp_s=cursor / fixture.sample_rate_hz,
            )
        )
        cursor += len(chunk)

    rolling = packets[-1].rolling
    assert rolling is not None
    assert rolling.median_f0_hz == pytest.approx(batch_pitch.median, abs=5.0)
    assert rolling.p5_f0_hz == pytest.approx(batch_pitch.p5_hz, abs=5.0)
    assert rolling.p95_f0_hz == pytest.approx(batch_pitch.p95_hz, abs=5.0)


def test_streaming_sibilants_track_batch_sibilants_on_fricative_fixture() -> None:
    fixture = fricative_like_noise(sample_rate_hz=44_100, duration_s=0.300, amplitude=0.4)
    batch = extract_sibilant_moments(
        _sound(fixture.samples, fixture.sample_rate_hz),
        _empty_voiced_info(),
    )
    assert batch is not None

    frame_size = round(FRAME_DURATION_S * fixture.sample_rate_hz)
    hop_size = round(HOP_DURATION_S * fixture.sample_rate_hz)
    views = []
    for start in range(0, len(fixture.samples) - frame_size + 1, hop_size):
        view = build_sibilant_frame_view(
            fixture.samples[start : start + frame_size].astype(np.float64),
            float(fixture.sample_rate_hz),
            start_time_s=start / fixture.sample_rate_hz,
        )
        if view is not None:
            views.append(view)
    peak_high_power = max(view.high_power for view in views)
    accumulator = StreamingSibilantAccumulator(
        sample_rate_hz=fixture.sample_rate_hz,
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

    live = accumulator.metrics()
    assert live.segment_count == batch.segment_count
    assert live.center_of_gravity_hz == pytest.approx(batch.center_of_gravity_hz, abs=50.0)
    assert live.spread_hz == pytest.approx(batch.spread_hz, abs=100.0)
    assert live.total_duration_s == pytest.approx(batch.total_duration_s, abs=0.020)


def test_experimental_resonance_uses_broad_design_tolerance_only() -> None:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=44_100,
        duration_s=0.300,
        formants_hz=(550.0, 1700.0, 2700.0),
    )

    live = estimate_live_resonance(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)

    assert live.confidence == "low"
    assert "experimental" in live.reasons
    assert live.f1_median_hz == pytest.approx(550.0, abs=250.0)
    assert live.f2_median_hz == pytest.approx(1700.0, abs=800.0)
    assert live.f3_median_hz == pytest.approx(2700.0, abs=1_200.0)
