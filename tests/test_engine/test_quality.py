"""Tests for engine.quality (SNR and clipping estimators)."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.analyzer import analyze_file
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.quality import (
    CLIPPING_WARNING_FRACTION,
    SNR_WARNING_THRESHOLD_DB,
    estimate_clipping_fraction,
    estimate_snr_db,
)


def _make_sound(samples: np.ndarray, sr: int = 16_000) -> parselmouth.Sound:
    return parselmouth.Sound(samples.astype(np.float64), sampling_frequency=sr)


def test_estimate_clipping_fraction_counts_flat_topped_samples() -> None:
    samples = np.array([0.0, 1.0, 1.0, 1.0, 0.5, -1.0, -1.0, -1.0])

    fraction = estimate_clipping_fraction(_make_sound(samples))

    assert fraction > CLIPPING_WARNING_FRACTION


def test_estimate_clipping_fraction_ignores_isolated_full_scale_crests() -> None:
    samples = np.array([0.0, 1.0, 0.0, -1.0, 0.0, 0.75, 0.0, -0.75])

    fraction = estimate_clipping_fraction(_make_sound(samples))

    assert fraction == 0.0


_PCM_RATE_HZ = 16_000


def _write_pcm16(path: Path, samples: np.ndarray) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(_PCM_RATE_HZ)
        handle.writeframes(samples.astype("<i2").tobytes())
    return path


def _sine_200hz(seconds: float = 2.0) -> np.ndarray:
    # 200 Hz at 16 kHz is 80 samples per cycle, so sample k of each cycle sits at k * 4.5 degrees.
    t = np.arange(int(_PCM_RATE_HZ * seconds)) / _PCM_RATE_HZ
    return np.sin(2 * np.pi * 200 * t)


def _positive_clipped_pcm16() -> np.ndarray:
    """0.9 sin + 0.4 clips at +32767 wherever sin >= 2/3: cycle samples 10-30 (45-135 degrees),
    21 of every 80. Samples 60 and 61 (the trough near -0.5) are then forced to -32768."""
    pcm = np.clip(np.round((0.9 * _sine_200hz() + 0.4) * 32767), -32768, 32767).astype(np.int16)
    pcm[60:62] = -32768
    return pcm


def test_estimate_clipping_fraction_counts_positive_rail_when_negative_rail_is_full_scale(
    tmp_path: Path,
) -> None:
    pcm = _positive_clipped_pcm16()

    fraction = estimate_clipping_fraction(load_audio(_write_pcm16(tmp_path / "clip.wav", pcm)))

    # 8,400 samples on +32767 plus 2 on -32768, out of 32,000.
    assert fraction == pytest.approx(8402 / 32000, abs=1e-6)


def test_estimate_clipping_fraction_counts_both_rails_of_symmetric_clipping(
    tmp_path: Path,
) -> None:
    # 1.5 sin clips wherever |sin| >= 2/3: cycle samples 10-30 on +32767 and 50-70 on -32768.
    pcm = np.clip(np.round(1.5 * _sine_200hz() * 32768), -32768, 32767).astype(np.int16)

    fraction = estimate_clipping_fraction(load_audio(_write_pcm16(tmp_path / "clip.wav", pcm)))

    # 8,400 samples on each rail, out of 32,000.
    assert fraction == pytest.approx(16800 / 32000, abs=1e-6)


def test_analyze_file_warns_when_16_bit_recording_clips_on_positive_rail(
    tmp_path: Path,
) -> None:
    result = analyze_file(_write_pcm16(tmp_path / "clip.wav", _positive_clipped_pcm16()))

    assert any(
        warning.startswith("Recording appears clipped") for warning in result.measurement_warnings
    )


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


def test_estimate_snr_ignores_voiceless_consonant_energy_in_unvoiced_pool():
    """Clean studio speech with high-energy voiceless consonants (/s/,
    /f/, /t/) in the unvoiced pool must still score well above the
    warning threshold. The min-statistics noise floor (p10 of unvoiced
    frames) must select the truly silent inter-word frames — not the
    fricatives — so clean studio audio doesn't incorrectly trip the
    noisy-recording warning. This is the regression guard for the
    bug where every CMU Arctic sample was flagged as low-SNR.
    """
    sr = 16_000
    rng = np.random.default_rng(seed=11)
    # Voiced segment: loud sine (speech energy).
    voiced_t = np.linspace(0, 1.0, sr, endpoint=False)
    voiced = 0.4 * np.sin(2 * np.pi * 200 * voiced_t)
    # Unvoiced "fricative" segment: broadband noise at a level typical
    # of sustained /s/ (only ~12 dB below the vowel, well above the
    # studio noise floor).
    fricative = 0.1 * rng.standard_normal(int(sr * 0.4))
    # Silent inter-word frames: a digital-silence gap of ~300 ms.
    silence = 1e-5 * rng.standard_normal(int(sr * 0.3))
    # A second voiced segment to keep the voiced pool well above the
    # 10-frame floor.
    voiced2_t = np.linspace(0, 0.8, int(sr * 0.8), endpoint=False)
    voiced2 = 0.4 * np.sin(2 * np.pi * 200 * voiced2_t)
    samples = np.concatenate((voiced, fricative, silence, voiced2))

    # Voicing covers the sine regions but NOT the fricative or silence.
    voiced_times = np.concatenate(
        (
            _voiced_times_for_range(0.0, 1.0),
            _voiced_times_for_range(1.7, 2.5),
        )
    )

    snr = estimate_snr_db(_make_sound(samples, sr), voiced_times)

    assert snr is not None
    # The bottom decile of the unvoiced pool should latch onto the
    # silence gap (far below the fricative), yielding a clean-studio
    # SNR well above the 30 dB warning threshold.
    assert snr >= SNR_WARNING_THRESHOLD_DB


def test_estimate_snr_short_circuits_to_clean_clamp_when_positive_unvoiced_pool_is_tiny():
    """Recordings with zero-padded silence (RAVDESS, trimmed corpora)
    must not crash the noise-floor estimate. When the unvoiced pool
    has fewer than ``_MIN_FRAMES_PER_POOL`` non-zero frames the true
    noise floor is below the quantization limit, so the estimator
    must short-circuit to the upper clamp rather than fall through to
    ``None`` (which would drop the warning entirely).

    This test is specifically constructed so the short-circuit branch
    is the *only* code path that yields ``80.0``: the few non-zero
    unvoiced frames are loud noise burst frames whose ``p10`` would
    yield an SNR near 0 dB if the short-circuit were removed.
    """
    sr = 16_000
    rng = np.random.default_rng(seed=13)
    # 0.5 s of voiced sine — 40 voiced frames at 25 ms / 12.5 ms hop.
    voiced = 0.4 * np.sin(2 * np.pi * 200 * np.linspace(0, 0.5, int(sr * 0.5), endpoint=False))
    # 50 ms noise burst at sigma comparable to the voiced amplitude —
    # this lands ~4 unvoiced frames into ``positive_unvoiced``, well
    # below the 10-frame floor that triggers the short-circuit.
    noise_burst = 0.3 * rng.standard_normal(int(sr * 0.05))
    # 1.5 s of exact-zero digital silence (≈120 zero-energy unvoiced
    # frames — the bulk of the pool, none of them positive).
    silence = np.zeros(int(sr * 1.5), dtype=np.float64)
    samples = np.concatenate((voiced, noise_burst, silence))
    voiced_times = _voiced_times_for_range(0.0, 0.5)

    snr = estimate_snr_db(_make_sound(samples, sr), voiced_times)

    assert snr == 80.0
    # If the short-circuit were removed, p10 of the four loud noise
    # frames would land near 0 dB — not the 80 dB upper clamp — so
    # this assertion specifically pins the short-circuit branch.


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


def test_harmonicity_undefined_frames_are_missing():
    from vocal_analyzer.engine.harmonicity import extract_hnr

    silent = _make_sound(np.zeros(16000))
    assert extract_hnr(silent).mean_hnr_db is None
    # Aperiodic drift supplies no harmonic frames despite nonzero amplitude.
    unvoiced = _make_sound(np.linspace(0.0, 0.1, 16000))
    assert extract_hnr(unvoiced).mean_hnr_db is None
    voiced = _make_sound(0.1 * np.sin(2 * np.pi * 120 * np.arange(16000) / 16000))
    assert isinstance(extract_hnr(voiced).mean_hnr_db, float)
