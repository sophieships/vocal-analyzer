"""Tests for voice-quality feature extraction."""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.pitch import extract_pitch_frame_track
from vocal_analyzer.engine.voice_quality import extract_cpps, extract_perturbation_measures


def test_extract_cpps_returns_high_value_for_periodic_signal() -> None:
    """A harmonic signal should produce a high CPPS (strong cepstral peak)."""
    sr = 44_100
    duration = 1.0
    f0 = 200.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * f0 * t) + 0.5 * np.sin(2 * np.pi * 2 * f0 * t)
    sound = parselmouth.Sound(samples, sampling_frequency=sr)

    cpps = extract_cpps(sound)

    assert cpps is not None
    assert cpps > 10.0  # periodic signals should score well above noise floor


def test_extract_cpps_returns_low_value_for_noise() -> None:
    """White noise should produce a low CPPS (weak cepstral peak)."""
    sr = 44_100
    rng = np.random.default_rng(42)
    noise = rng.normal(0, 0.5, sr)
    sound = parselmouth.Sound(noise, sampling_frequency=sr)

    cpps = extract_cpps(sound)

    assert cpps is not None
    assert cpps < 10.0  # noise should score much lower than periodic signals


def test_extract_cpps_returns_none_for_silence() -> None:
    """Silent audio should return None (CPPS is non-positive)."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    assert extract_cpps(sound) is None


def test_extract_perturbation_measures_returns_low_values_for_periodic_signal() -> None:
    sr = 44_100
    duration = 1.0
    f0 = 200.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    sound = parselmouth.Sound(np.sin(2 * np.pi * f0 * t), sampling_frequency=sr)

    measures = extract_perturbation_measures(
        sound,
        extract_pitch_frame_track(sound),
    )

    assert measures is not None
    assert measures.jitter_local_percent is not None
    assert measures.shimmer_local_percent is not None
    assert measures.jitter_local_percent < 0.1
    assert measures.shimmer_local_percent < 0.1


def test_unvoiced_track_withholds_perturbation():
    sound = parselmouth.Sound(np.zeros(16000), 16000)
    assert extract_perturbation_measures(sound, extract_pitch_frame_track(sound)) is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"jitter_local_percent": float("nan"), "shimmer_local_percent": None},
        {"jitter_local_percent": -0.5, "shimmer_local_percent": None},
        {"jitter_local_percent": None, "shimmer_local_percent": -0.5},
    ],
)
def test_perturbation_measures_reject_invalid_field(
    kwargs: dict[str, float | None],
) -> None:
    from vocal_analyzer.engine.voice_quality import PerturbationMeasures

    with pytest.raises(ValueError, match="must be finite and non-negative"):
        PerturbationMeasures(**kwargs)
