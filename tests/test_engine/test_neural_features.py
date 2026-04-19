"""Tests for Kaldi-style log-mel Fbank features."""

from __future__ import annotations

import numpy as np
import pytest

from vocal_analyzer.engine.neural.features import compute_fbank_features


def _make_sine(duration_s: float, freq_hz: float, sample_rate_hz: int) -> np.ndarray:
    t = np.arange(int(duration_s * sample_rate_hz)) / sample_rate_hz
    return np.sin(2.0 * np.pi * freq_hz * t).astype(np.float32)


def test_compute_fbank_features_default_shape_and_dtype() -> None:
    samples = _make_sine(2.0, 440.0, 16_000)

    feats = compute_fbank_features(samples, 16_000)

    # 2 s at 16 kHz with 400-sample frames and 160-sample hop:
    #   1 + (32000 - 400) // 160 = 198 frames.
    assert feats.shape == (198, 80)
    assert feats.dtype == np.float32
    assert np.all(np.isfinite(feats))


def test_compute_fbank_features_silence_is_flat() -> None:
    """Silence inputs produce per-frame identical log-energies.

    After CMVN (per-utterance mean subtraction), every entry should be
    exactly zero because each frame has the same energy.
    """
    samples = np.zeros(32_000, dtype=np.float32)

    feats = compute_fbank_features(samples, 16_000)

    assert feats.shape == (198, 80)
    np.testing.assert_allclose(feats, 0.0, atol=1e-6)


def test_compute_fbank_features_sine_peak_bin_matches_frequency() -> None:
    """Silence + tone concentrates tone-frame energy in the 1 kHz mel bin.

    Stationary sines are flattened by per-utterance mean subtraction
    (every frame has the same spectrum, so CMVN zeroes them), so the
    test uses a non-stationary silence-then-tone input where tone
    frames stand out from the log-floor baseline.
    """
    sample_rate = 16_000
    freq = 1_000.0
    silence = np.zeros(sample_rate, dtype=np.float32)
    tone = _make_sine(1.0, freq, sample_rate)
    samples = np.concatenate([silence, tone])

    feats = compute_fbank_features(samples, sample_rate)

    # Drop the boundary frames that straddle silence and tone; frames
    # ≈100+ are fully inside the tone half at 10 ms hop.
    tone_feats = feats[110:, :]
    peak_bin = int(np.argmax(tone_feats.mean(axis=0)))

    # Expected mel bin centre closest to 1 kHz under the default config.
    mel_edges = np.linspace(
        1127.0 * np.log(1.0 + 20.0 / 700.0),
        1127.0 * np.log(1.0 + 7_600.0 / 700.0),
        82,
    )
    hz_edges = 700.0 * (np.exp(mel_edges / 1127.0) - 1.0)
    centers = hz_edges[1:-1]
    expected_bin = int(np.argmin(np.abs(centers - freq)))

    # Triangular filter overlap plus the 25 ms window's spectral leakage
    # can nudge the apparent peak by a couple of bins.
    assert abs(peak_bin - expected_bin) <= 3


def test_compute_fbank_features_short_input_returns_empty() -> None:
    samples = np.zeros(100, dtype=np.float32)  # <1 frame at 16 kHz

    feats = compute_fbank_features(samples, 16_000)

    assert feats.shape == (0, 80)
    assert feats.dtype == np.float32


def test_compute_fbank_features_respects_custom_n_mels() -> None:
    samples = _make_sine(1.0, 500.0, 16_000)

    feats = compute_fbank_features(samples, 16_000, n_mels=40)

    assert feats.shape[1] == 40


def test_compute_fbank_features_rejects_multi_dimensional() -> None:
    stereo = np.zeros((2, 32_000), dtype=np.float32)

    with pytest.raises(ValueError, match="1-D mono"):
        compute_fbank_features(stereo, 16_000)


def test_compute_fbank_features_rejects_aliasing_sample_rate() -> None:
    samples = np.zeros(32_000, dtype=np.float32)

    with pytest.raises(ValueError, match="aliasing"):
        compute_fbank_features(samples, 8_000)


def test_compute_fbank_features_rejects_non_positive_frames() -> None:
    samples = _make_sine(1.0, 500.0, 16_000)

    with pytest.raises(ValueError, match="must be positive"):
        compute_fbank_features(samples, 16_000, frame_length_s=0.0)


def test_compute_fbank_features_drops_non_finite_input() -> None:
    samples = _make_sine(2.0, 440.0, 16_000)
    # Inject a few NaNs; they should be filtered before framing, not
    # propagate into the output.
    samples[100:110] = np.nan

    feats = compute_fbank_features(samples, 16_000)

    assert np.all(np.isfinite(feats))


def test_compute_fbank_features_frame_count_for_known_length() -> None:
    """16 kHz, 1 s input → 1 + (16000-400)//160 = 98 frames."""
    samples = np.zeros(16_000, dtype=np.float32)

    feats = compute_fbank_features(samples, 16_000)

    assert feats.shape == (98, 80)
