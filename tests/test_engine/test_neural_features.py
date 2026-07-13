"""Tests for Kaldi-style log-mel Fbank features."""

from __future__ import annotations

import numpy as np
import pytest

from vocal_analyzer.engine.neural.features import (
    _povey_window,
    compute_fbank_features,
)


def _make_sine(duration_s: float, freq_hz: float, sample_rate_hz: int) -> np.ndarray:
    t = np.arange(int(duration_s * sample_rate_hz)) / sample_rate_hz
    return np.sin(2.0 * np.pi * freq_hz * t).astype(np.float32)


def _reference_fixture_input() -> np.ndarray:
    """A tiny deterministic 60 ms signal (four 25 ms frames at 10 ms hop)."""
    sr = 16_000
    t = np.arange(0, 0.06, 1.0 / sr)
    return (np.sin(2 * np.pi * 175 * t) + 0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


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


def test_povey_window_matches_kaldi_definition() -> None:
    """The window is Povey (``hann**0.85``), not Hamming (issue #431).

    Povey decays to exactly zero at both edges (Hamming does not), and its
    interior equals ``np.hanning(N)**0.85`` by definition.
    """
    win = _povey_window(400)

    assert win[0] == pytest.approx(0.0, abs=1e-12)
    assert win[-1] == pytest.approx(0.0, abs=1e-12)
    np.testing.assert_allclose(win, np.hanning(400) ** 0.85, atol=1e-12)
    # Distinct from Hamming, whose endpoints are 0.08.
    assert abs(win[0] - np.hamming(400)[0]) > 0.05


def test_compute_fbank_features_removes_dc_offset_per_frame() -> None:
    """A constant offset added to the whole signal leaves the fbank unchanged.

    Kaldi removes the DC offset inside each frame, so any additive constant is
    subtracted away frame-by-frame before pre-emphasis and windowing. The
    offset is applied in float64 so the check exercises the algorithm rather
    than float32 catastrophic cancellation in near-silent mel bins.
    """
    base = _reference_fixture_input().astype(np.float64)

    feats = compute_fbank_features(base, 16_000)
    feats_offset = compute_fbank_features(base + 100.0, 16_000)

    np.testing.assert_allclose(feats, feats_offset, atol=1e-4)


def test_compute_fbank_features_matches_kaldi_reference_fixture() -> None:
    """Pin the aligned Kaldi front-end against hand-derived reference values.

    The expected literals were computed by an independent, explicit-loop
    implementation of Kaldi's per-frame ``ProcessWindow`` recipe (DC-offset
    removal → 0.97 pre-emphasis with ``y[0]=x[0]*(1-0.97)`` → Povey window →
    512-pt power spectrum → 80 HTK-mel filters over 20-7600 Hz → natural log
    with a 1e-10 floor → per-utterance mean subtraction). That reference agreed
    with ``compute_fbank_features`` to a max absolute difference of 0.0 on this
    input; the values below are the resulting float32 outputs, pinned so any
    future drift in the front-end is caught. Regenerate only with a deliberate,
    reviewed recipe change.
    """
    feats = compute_fbank_features(_reference_fixture_input(), 16_000)

    assert feats.shape == (4, 80)
    # First frame, mel bins 0-5.
    np.testing.assert_allclose(
        feats[0, 0:6],
        [0.132282, 1.669912, -0.050500, 0.000716, -0.001031, -0.001069],
        atol=2e-4,
    )
    # Last frame, mel bins 38-43.
    np.testing.assert_allclose(
        feats[3, 38:44],
        [-0.060370, -0.256146, -0.110769, -0.220045, -0.200515, -0.143124],
        atol=2e-4,
    )
    # Per-utterance mean subtraction leaves every column zero-mean.
    np.testing.assert_allclose(feats.mean(axis=0), 0.0, atol=1e-6)
