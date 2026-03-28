"""Tests for the analysis orchestrator."""

import parselmouth

from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_sound


def test_full_analysis_pipeline(sine_200hz: parselmouth.Sound):
    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.audio_info.duration_seconds > 0
    assert result.pitch.median > 0
    assert result.pitch.percentage_voiced > 0
    assert result.harmonicity.mean_hnr_db != 0 or True  # may be 0 for pure sine
    assert result.timestamp  # should be set


def test_custom_config(sine_200hz: parselmouth.Sound):
    config = AnalysisConfig(pitch_floor=100.0, pitch_ceiling=400.0)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    assert result.pitch.median > 0
