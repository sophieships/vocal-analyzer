"""Tests for realtime live voice-quality proxy metrics."""

import numpy as np
import pytest

from tests.helpers.streaming_audio import deterministic_noise, silence, vowel_like_harmonic
from vocal_analyzer.realtime.quality import estimate_live_quality


def test_live_quality_proxy_returns_periodicity_and_spectral_cues() -> None:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.120,
    )

    estimate = estimate_live_quality(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
    )

    assert estimate.confidence in {"low", "moderate"}
    assert estimate.reasons == ("live_preview", "experimental")
    assert estimate.periodicity is not None
    assert estimate.periodicity >= 0.25
    assert estimate.brightness is not None
    assert 0.0 <= estimate.brightness <= 1.0
    assert estimate.spectral_slope_db_per_octave is not None


def test_live_quality_rejects_too_short_windows() -> None:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.040,
    )

    estimate = estimate_live_quality(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)

    assert estimate.confidence == "unavailable"
    assert estimate.reasons == ("warming_up",)
    assert estimate.periodicity is None


def test_live_quality_rejects_silence_and_noise() -> None:
    silent = silence(sample_rate_hz=16_000, duration_s=0.120)
    noisy = deterministic_noise(sample_rate_hz=16_000, duration_s=0.120, amplitude=0.1)

    silence_estimate = estimate_live_quality(
        silent.samples,
        sample_rate_hz=silent.sample_rate_hz,
    )
    noise_estimate = estimate_live_quality(
        noisy.samples,
        sample_rate_hz=noisy.sample_rate_hz,
        periodicity_floor=0.45,
    )

    assert silence_estimate.confidence == "unavailable"
    assert silence_estimate.reasons == ("insufficient_signal",)
    assert noise_estimate.confidence == "unavailable"
    assert noise_estimate.reasons == ("low_snr",)


def test_live_quality_does_not_emit_final_only_voice_quality_fields() -> None:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.120,
    )

    data = estimate_live_quality(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
    ).to_dict()

    assert set(data) == {
        "confidence",
        "reasons",
        "periodicity",
        "brightness",
        "spectral_slope_db_per_octave",
    }
    for final_only in ("jitter", "shimmer", "cpps", "h1_a3_db", "ltas"):
        assert final_only not in data


def test_live_quality_rejects_invalid_input() -> None:
    with pytest.raises(ValueError, match="integer"):
        estimate_live_quality(np.zeros(100), sample_rate_hz=True)
    with pytest.raises(ValueError, match="mono"):
        estimate_live_quality(np.zeros((2, 100)), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="finite"):
        estimate_live_quality(np.array([0.0, np.nan]), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="periodicity_floor"):
        estimate_live_quality(np.zeros(100), sample_rate_hz=16_000, periodicity_floor=2.0)
