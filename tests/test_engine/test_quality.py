"""Tests for engine.quality (SNR estimator)."""

from __future__ import annotations

import numpy as np
import parselmouth

from vocal_analyzer.engine.quality import (
    SNR_WARNING_THRESHOLD_DB,
    estimate_snr_db,
)


def _make_sound(samples: np.ndarray, sr: int = 16_000) -> parselmouth.Sound:
    return parselmouth.Sound(samples.astype(np.float64), sampling_frequency=sr)


def _voiced_times_for_range(start_s: float, end_s: float, step_s: float = 0.01) -> np.ndarray:
    """Approximate the pitch tracker's per-frame voiced timestamps over [start, end)."""
    return np.arange(start_s, end_s, step_s)


def test_estimate_snr_returns_high_value_for_loud_voiced_quiet_unvoiced():
    """A signal whose voiced segment is much louder than its unvoiced
    segment yields a large 10*log10(voiced/unvoiced) ratio."""
    sr = 16_000
    duration = 2.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    rng = np.random.default_rng(seed=42)
    loud = 0.5 * np.sin(2 * np.pi * 200 * t[: len(t) // 2])
    quiet = 0.0005 * rng.standard_normal(len(t) // 2)
    samples = np.concatenate((loud, quiet))
    voiced_times = _voiced_times_for_range(0.0, 1.0)

    snr = estimate_snr_db(_make_sound(samples, sr), voiced_times)

    assert snr is not None
    # 0.5 vs 0.0005 amplitude ≈ 60 dB power ratio, well above the warning floor.
    assert snr >= SNR_WARNING_THRESHOLD_DB


def test_estimate_snr_returns_low_value_when_voiced_and_unvoiced_pools_match():
    """White noise split evenly between voiced and unvoiced pools has
    nearly identical mean energies → SNR estimate near 0 dB."""
    sr = 16_000
    duration = 2.0
    rng = np.random.default_rng(seed=7)
    samples = 0.1 * rng.standard_normal(int(sr * duration))
    voiced_times = _voiced_times_for_range(0.0, 1.0)

    snr = estimate_snr_db(_make_sound(samples, sr), voiced_times)

    assert snr is not None
    assert snr < SNR_WARNING_THRESHOLD_DB


def test_estimate_snr_returns_none_for_silent_audio():
    """All-zero audio has mean energy zero in both pools — undefined ratio."""
    sr = 16_000
    samples = np.zeros(sr * 2, dtype=np.float64)
    voiced_times = _voiced_times_for_range(0.0, 1.0)

    assert estimate_snr_db(_make_sound(samples, sr), voiced_times) is None


def test_estimate_snr_returns_none_for_audio_below_minimum_frame_count():
    """Audio shorter than the minimum frame budget can't produce a
    meaningful pool comparison; return None instead of a noisy estimate."""
    sr = 16_000
    samples = np.zeros(int(sr * 0.05), dtype=np.float64)
    # 50 ms at 16 kHz = 800 samples; with 25 ms frames + 12.5 ms hop,
    # that's only ~3 frames, well under the 10-frame minimum.

    assert estimate_snr_db(_make_sound(samples, sr), np.array([])) is None


def test_estimate_snr_returns_none_for_sustained_vowel_no_unvoiced_frames():
    """A clean sustained vowel has no silence to anchor a noise floor.
    The estimator must return ``None`` rather than a misleading number
    that would fire the noisy-recording warning on every studio
    sustained-vowel recording — this is the core fix for the
    percentile-difference bug.
    """
    sr = 16_000
    duration = 2.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = 0.4 * np.sin(2 * np.pi * 200 * t)
    # Voicing covers the entire recording — no unvoiced frames at all.
    voiced_times = _voiced_times_for_range(0.0, duration)

    assert estimate_snr_db(_make_sound(samples, sr), voiced_times) is None


def test_estimate_snr_returns_none_when_voiced_times_empty():
    """Pure-silence / no-voicing case: voiced pool is empty → undefined."""
    sr = 16_000
    duration = 2.0
    rng = np.random.default_rng(seed=3)
    samples = 0.01 * rng.standard_normal(int(sr * duration))

    assert estimate_snr_db(_make_sound(samples, sr), np.array([])) is None


def test_estimate_snr_clamps_extreme_studio_ratios_to_upper_bound():
    """When the unvoiced pool is near digital silence the raw ratio can
    exceed 100 dB; the displayed value must be capped at 80 dB."""
    sr = 16_000
    duration = 2.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    loud = 0.5 * np.sin(2 * np.pi * 200 * t[: len(t) // 2])
    near_silence = 1e-9 * np.ones(len(t) // 2)
    samples = np.concatenate((loud, near_silence))
    voiced_times = _voiced_times_for_range(0.0, 1.0)

    snr = estimate_snr_db(_make_sound(samples, sr), voiced_times)

    assert snr is not None
    assert snr <= 80.0
