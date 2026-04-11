"""Smoke tests for the PESTO pitch evaluation spike."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import parselmouth
import pytest

pesto = pytest.importorskip("pesto")
torch = pytest.importorskip("torch")

from spikes.pesto_eval import (  # noqa: E402
    PestoCandidate,
    candidate_to_comparable,
    compute_drift,
    derive_pesto_stats,
)


@pytest.fixture()
def sine_wav(tmp_path: Path) -> Path:
    """Write a 200 Hz sine wave to a temp WAV file."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = 0.5 * np.sin(2 * np.pi * 200 * t)
    sound = parselmouth.Sound(samples, sampling_frequency=sr)
    wav_path = tmp_path / "sine_200hz.wav"
    sound.save(str(wav_path), parselmouth.SoundFileFormat.WAV)
    return wav_path


def test_derive_pesto_stats_on_synthetic_sine() -> None:
    """PESTO stat derivation produces reasonable values on a 200 Hz sine."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    audio = torch.from_numpy(
        (0.5 * np.sin(2 * np.pi * 200 * t)).astype(np.float32),
    )

    _timestamps, pitch_hz, confidence, _ = pesto.predict(
        audio, sr, step_size=10.0,
    )

    result = derive_pesto_stats(
        np.asarray(pitch_hz, dtype=np.float64),
        np.asarray(confidence, dtype=np.float64),
        len(pitch_hz),
        threshold=0.5,
    )

    assert isinstance(result, PestoCandidate)
    assert result.voiced_count > 0
    assert result.percentage_voiced > 0
    # Median should be near 200 Hz for a clean sine
    assert 150 < result.median < 250


def test_derive_pesto_stats_empty_voicing() -> None:
    """Empty voicing returns zero stats and None optionals."""
    pitch = np.zeros(100)
    conf = np.zeros(100)
    result = derive_pesto_stats(pitch, conf, 100, threshold=0.5)

    assert result.voiced_count == 0
    assert result.percentage_voiced == 0.0
    assert result.std_dev_semitones is None
    assert result.min_p5_hz is None


def test_compute_drift_shape() -> None:
    """Drift computation returns expected keys."""
    praat = {
        "mean": 200.0, "median": 200.0, "min": 180.0, "max": 220.0,
        "std_dev": 5.0, "std_dev_semitones": 0.5, "range": 40.0,
        "percentage_voiced": 0.95,
    }
    pesto_stats = {
        "mean": 198.0, "median": 199.0, "min": 178.0, "max": 218.0,
        "std_dev": 4.5, "std_dev_semitones": 0.48, "range": 40.0,
        "percentage_voiced": 0.90,
    }
    drift = compute_drift(praat, pesto_stats)

    assert "mean" in drift
    assert "median" in drift
    assert "within_tolerance" in drift["mean"]
    assert drift["mean"]["absolute"] is not None


def test_candidate_to_comparable_keys() -> None:
    """Converted candidate has correct keys for drift computation."""
    c = PestoCandidate(
        threshold=0.5,
        mean=200.0, median=200.0, min_hz=180.0, max_hz=220.0,
        std_dev=5.0, range_hz=40.0, percentage_voiced=0.9,
        std_dev_semitones=0.5, min_p5_hz=185.0,
        voiced_count=100, total_frames=110,
    )
    d = candidate_to_comparable(c)
    assert "mean" in d
    assert "median" in d
    assert "range" in d
    assert "percentage_voiced" in d
