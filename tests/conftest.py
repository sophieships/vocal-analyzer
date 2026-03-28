"""Shared test fixtures — synthetic audio for deterministic testing."""

import numpy as np
import parselmouth
import pytest


@pytest.fixture
def sine_200hz() -> parselmouth.Sound:
    """A 200 Hz sine wave — clearly in the feminine F0 range."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 200 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture
def sine_120hz() -> parselmouth.Sound:
    """A 120 Hz sine wave — clearly in the masculine F0 range."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 120 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture
def sine_170hz() -> parselmouth.Sound:
    """A 170 Hz sine wave — in the androgynous F0 range."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 170 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture
def short_sine() -> parselmouth.Sound:
    """A very short sine wave (0.5s) — below minimum duration."""
    sr = 44100
    duration = 0.5
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 200 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture
def silence() -> parselmouth.Sound:
    """Pure silence — no voiced frames."""
    sr = 44100
    duration = 2.0
    samples = np.zeros(int(sr * duration))
    return parselmouth.Sound(samples, sampling_frequency=sr)
