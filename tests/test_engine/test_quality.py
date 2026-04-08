"""Tests for engine.quality (SNR estimator)."""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.quality import (
    SNR_WARNING_THRESHOLD_DB,
    estimate_snr_db,
)


def _make_sound(samples: np.ndarray, sr: int = 16_000) -> parselmouth.Sound:
    return parselmouth.Sound(samples.astype(np.float64), sampling_frequency=sr)


def test_estimate_snr_returns_high_value_for_clean_speech_pattern():
    """A signal with clear loud/quiet alternation produces a high SNR
    estimate (the percentile difference between speech-energy frames
    and noise-floor frames is large)."""
    sr = 16_000
    duration = 2.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    # Loud tone in the first half, quiet noise in the second half.
    rng = np.random.default_rng(seed=42)
    loud = 0.5 * np.sin(2 * np.pi * 200 * t[: len(t) // 2])
    quiet = 0.0005 * rng.standard_normal(len(t) // 2)
    samples = np.concatenate((loud, quiet))

    snr = estimate_snr_db(_make_sound(samples, sr))

    assert snr is not None
    # The 60 dB amplitude ratio between loud and quiet should produce
    # an estimate well above the warning floor.
    assert snr >= SNR_WARNING_THRESHOLD_DB


def test_estimate_snr_returns_low_value_for_pure_noise():
    """Uniform noise has no loud/quiet contrast, so the percentile
    difference is small and the SNR estimate is correspondingly low."""
    sr = 16_000
    rng = np.random.default_rng(seed=7)
    samples = 0.1 * rng.standard_normal(sr * 2)

    snr = estimate_snr_db(_make_sound(samples, sr))

    assert snr is not None
    assert snr < SNR_WARNING_THRESHOLD_DB


def test_estimate_snr_returns_none_for_silent_audio():
    sr = 16_000
    samples = np.zeros(sr * 2, dtype=np.float64)

    assert estimate_snr_db(_make_sound(samples, sr)) is None


def test_estimate_snr_returns_none_for_audio_below_minimum_frame_count():
    """Audio shorter than the minimum frame budget can't produce a
    meaningful percentile difference; return None instead of a noisy
    single-frame estimate."""
    sr = 16_000
    samples = np.zeros(int(sr * 0.05), dtype=np.float64)
    # 50 ms at 16 kHz = 800 samples; with 25 ms frames + 12.5 ms hop,
    # that's only ~3 frames, well under the 10-frame minimum.

    assert estimate_snr_db(_make_sound(samples, sr)) is None


@pytest.mark.parametrize("frequency_hz", [120.0, 200.0])
def test_estimate_snr_does_not_blow_up_on_pure_tone(frequency_hz: float):
    """A clean sustained tone gives a finite SNR estimate (not None,
    not NaN, not negative). The exact value isn't asserted because the
    "long-term percentile" interpretation degenerates for sustained
    signals — what we care about is that the estimator doesn't crash
    or return nonsense."""
    sr = 16_000
    t = np.linspace(0, 2.0, sr * 2, endpoint=False)
    samples = 0.4 * np.sin(2 * np.pi * frequency_hz * t)

    snr = estimate_snr_db(_make_sound(samples, sr))

    assert snr is not None
    assert np.isfinite(snr)
    assert snr >= 0.0
