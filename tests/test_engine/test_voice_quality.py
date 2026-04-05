"""Tests for voice-quality feature extraction."""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.voice_quality import extract_spectral_tilt


def test_extract_spectral_tilt_returns_h1_minus_h2_difference() -> None:
    sample_rate = 44_100
    duration = 1.0
    f0 = 200.0
    time = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    samples = np.sin(2 * np.pi * f0 * time) + 0.5 * np.sin(2 * np.pi * 2 * f0 * time)
    sound = parselmouth.Sound(samples, sampling_frequency=sample_rate)

    spectral_tilt = extract_spectral_tilt(sound, pitch_median_hz=f0)

    assert spectral_tilt == pytest.approx(6.0, abs=1.0)


def test_extract_spectral_tilt_returns_none_for_non_positive_pitch() -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    assert extract_spectral_tilt(sound, pitch_median_hz=0.0) is None


def test_extract_spectral_tilt_returns_none_when_second_harmonic_exceeds_nyquist() -> None:
    sound = parselmouth.Sound(np.zeros(4_000), sampling_frequency=4_000)

    assert extract_spectral_tilt(sound, pitch_median_hz=2_100.0) is None
