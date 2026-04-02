"""Tests for the analysis orchestrator."""

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_sound
from vocal_analyzer.engine.audio import AudioTooShortError, UnusableAudioError


def test_full_analysis_pipeline(sine_200hz: parselmouth.Sound):
    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.audio_info.duration_seconds > 0
    assert result.pitch.median > 0
    assert result.pitch.percentage_voiced > 0
    # HNR may be 0 for pure sine, just check it exists
    assert isinstance(result.harmonicity.mean_hnr_db, float)
    assert result.timestamp  # should be set


def test_custom_config(sine_200hz: parselmouth.Sound):
    config = AnalysisConfig(pitch_floor=100.0, pitch_ceiling=400.0)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    assert result.pitch.median > 0


def test_analyze_sound_rejects_short_audio(short_sine: parselmouth.Sound):
    with pytest.raises(AudioTooShortError, match="too short to analyze"):
        analyze_sound(short_sine, file_path="short.wav")


def test_analyze_sound_rejects_silence(silence: parselmouth.Sound):
    with pytest.raises(UnusableAudioError, match="no voiced audio"):
        analyze_sound(silence, file_path="silence.wav")


def test_analyze_sound_rejects_constant_unvoiced_audio():
    sound = parselmouth.Sound(np.ones(44_100 * 2) * 0.1, sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="no voiced audio"):
        analyze_sound(sound, file_path="constant.wav")


def test_analyze_sound_rejects_empty_audio():
    sound = parselmouth.Sound(np.array([]), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="empty"):
        analyze_sound(sound, file_path="empty.wav")


def test_analyze_sound_rejects_non_finite_audio():
    sound = parselmouth.Sound(np.full(44_100, np.nan), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="non-finite"):
        analyze_sound(sound, file_path="nan.wav")
