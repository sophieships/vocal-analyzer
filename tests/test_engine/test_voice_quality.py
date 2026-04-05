"""Tests for voice-quality feature extraction."""

from __future__ import annotations

import logging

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


@pytest.mark.parametrize(
    "pitch_median_hz",
    [0.0, float("nan"), float("inf"), float("-inf")],
)
def test_extract_spectral_tilt_returns_none_for_invalid_pitch(pitch_median_hz: float) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    assert extract_spectral_tilt(sound, pitch_median_hz=pitch_median_hz) is None


def test_extract_spectral_tilt_returns_none_when_second_harmonic_exceeds_nyquist() -> None:
    sound = parselmouth.Sound(np.zeros(4_000), sampling_frequency=4_000)

    assert extract_spectral_tilt(sound, pitch_median_hz=2_100.0) is None


def test_extract_spectral_tilt_returns_none_for_silent_audio() -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    assert extract_spectral_tilt(sound, pitch_median_hz=200.0) is None


def test_extract_spectral_tilt_logs_warning_when_spectrum_computation_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _BoomSound:
        sampling_frequency = 44_100

        def to_spectrum(self):
            raise RuntimeError("boom")

    with caplog.at_level(logging.WARNING):
        result = extract_spectral_tilt(_BoomSound(), pitch_median_hz=200.0)

    assert result is None
    assert "failed while computing whole-recording H1-H2" in caplog.text
