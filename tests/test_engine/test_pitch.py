"""Tests for pitch extraction."""

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.pitch import _std_dev_semitones, extract_pitch


def test_pitch_200hz_sine(sine_200hz: parselmouth.Sound):
    result, _voiced_info = extract_pitch(sine_200hz)
    # A 200 Hz sine should be detected near 200 Hz
    assert 195 < result.median < 205
    assert 195 < result.mean < 205
    assert result.percentage_voiced > 0.5


def test_pitch_120hz_sine(sine_120hz: parselmouth.Sound):
    result, _voiced_info = extract_pitch(sine_120hz)
    assert 115 < result.median < 125
    assert result.percentage_voiced > 0.5


def test_pitch_silence(silence: parselmouth.Sound):
    result, voiced_info = extract_pitch(silence)
    assert result.median == 0.0
    assert result.percentage_voiced == 0.0
    assert result.std_dev_semitones is None
    assert len(voiced_info.voiced_times) == 0


def test_voiced_info_has_times(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    assert len(voiced_info.voiced_times) > 0
    assert voiced_info.total_frames > 0


def test_std_dev_semitones_uses_log_pitch_scale():
    voiced_values = np.array([100.0, 200.0, 400.0])

    std_dev = _std_dev_semitones(voiced_values)

    assert std_dev == pytest.approx(9.797958971132712)


def test_std_dev_semitones_empty_array_returns_zero():
    assert _std_dev_semitones(np.array([])) == 0.0


def test_std_dev_semitones_non_positive_median_returns_zero():
    assert _std_dev_semitones(np.array([0.0])) == 0.0


def test_std_dev_semitones_single_positive_value_returns_zero():
    assert _std_dev_semitones(np.array([220.0])) == 0.0
