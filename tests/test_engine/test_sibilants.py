"""Tests for heuristic sibilant detection."""

from __future__ import annotations

import numpy as np
import parselmouth

from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.sibilants import _detect_candidate_frames


def _sound(samples: np.ndarray, sample_rate: int = 44_100) -> parselmouth.Sound:
    return parselmouth.Sound(samples.astype(float), sampling_frequency=sample_rate)


def _tone(freq_hz: float, *, duration_s: float = 0.3, sample_rate: int = 44_100) -> np.ndarray:
    t = np.arange(int(duration_s * sample_rate)) / sample_rate
    return 0.25 * np.sin(2 * np.pi * freq_hz * t)


def _voiced_info(times: np.ndarray | None = None) -> VoicedFrameInfo:
    voiced_times = np.array([]) if times is None else times
    return VoicedFrameInfo(
        voiced_times=voiced_times,
        voiced_mask=np.array([], dtype=bool),
        total_frames=0,
    )


def test_detect_candidate_frames_finds_high_frequency_frication() -> None:
    frames = _detect_candidate_frames(_sound(_tone(6_500.0)), _voiced_info())

    assert frames
    assert all(frame.center_of_gravity_hz > 5_000.0 for frame in frames)
    assert all(frame.high_band_ratio > 0.5 for frame in frames)
    assert all(frame.zero_crossing_rate > 3_000.0 for frame in frames)


def test_detect_candidate_frames_rejects_silence() -> None:
    samples = np.zeros(44_100 // 2)

    assert _detect_candidate_frames(_sound(samples), _voiced_info()) == []


def test_detect_candidate_frames_rejects_low_band_signal() -> None:
    frames = _detect_candidate_frames(_sound(_tone(2_500.0)), _voiced_info())

    assert frames == []


def test_detect_candidate_frames_rejects_voiced_tone() -> None:
    frames = _detect_candidate_frames(_sound(_tone(200.0)), _voiced_info())

    assert frames == []


def test_detect_candidate_frames_rejects_low_sample_rate() -> None:
    samples = _tone(6_000.0, sample_rate=12_000)

    assert _detect_candidate_frames(_sound(samples, sample_rate=12_000), _voiced_info()) == []


def test_detect_candidate_frames_respects_voiced_frame_gating() -> None:
    samples = _tone(6_500.0)
    voiced_times = np.arange(0.0, 0.3, 0.01)

    assert _detect_candidate_frames(_sound(samples), _voiced_info(voiced_times)) == []
