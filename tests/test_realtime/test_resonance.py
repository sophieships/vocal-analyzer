"""Tests for experimental realtime resonance estimates."""

import numpy as np
import pytest

from tests.helpers.streaming_audio import deterministic_noise, silence, vowel_like_harmonic
from vocal_analyzer.realtime.resonance import estimate_live_resonance


def test_live_resonance_returns_ordered_experimental_formants_for_vowel() -> None:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.300,
        formants_hz=(550.0, 1700.0, 2700.0),
    )

    estimate = estimate_live_resonance(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
    )

    assert estimate.confidence == "low"
    assert estimate.reasons == ("experimental", "trailing_window")
    assert estimate.f1_median_hz == pytest.approx(550.0, abs=150.0)
    assert estimate.f2_median_hz is not None
    assert estimate.f3_median_hz is not None
    assert estimate.f1_median_hz < estimate.f2_median_hz < estimate.f3_median_hz
    assert estimate.formant_dispersion_hz is not None
    assert estimate.formant_dispersion_hz > 0


def test_live_resonance_rejects_too_short_unvoiced_and_noisy_windows() -> None:
    short = vowel_like_harmonic(f0_hz=180.0, sample_rate_hz=16_000, duration_s=0.060)
    silent = silence(sample_rate_hz=16_000, duration_s=0.300)
    noisy = deterministic_noise(sample_rate_hz=16_000, duration_s=0.300, amplitude=0.1)

    assert estimate_live_resonance(
        short.samples,
        sample_rate_hz=short.sample_rate_hz,
    ).reasons == ("warming_up",)
    assert (
        estimate_live_resonance(
            silent.samples,
            sample_rate_hz=silent.sample_rate_hz,
        ).confidence
        == "unavailable"
    )
    assert estimate_live_resonance(
        noisy.samples,
        sample_rate_hz=noisy.sample_rate_hz,
    ).reasons == ("insufficient_voiced_frames",)


def test_live_resonance_honors_the_voicing_level_gate() -> None:
    """A quiet but periodic window must not yield formant rows when the shared
    voicing level gate (min_rms) says it is below speech level."""
    quiet = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.300,
        formants_hz=(550.0, 1700.0, 2700.0),
    )
    quiet_samples = quiet.samples * 0.002  # scale well below the -50 dBFS gate

    estimate = estimate_live_resonance(
        quiet_samples,
        sample_rate_hz=quiet.sample_rate_hz,
        min_rms=10.0 ** (-50.0 / 20.0),
    )

    assert estimate.confidence == "unavailable"
    assert estimate.formant_dispersion_hz is None

    with pytest.raises(ValueError, match="min_rms"):
        estimate_live_resonance(
            quiet_samples,
            sample_rate_hz=quiet.sample_rate_hz,
            min_rms=-0.5,
        )


def test_live_resonance_is_hidden_by_experimental_reason_code() -> None:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=44_100,
        duration_s=0.300,
        formants_hz=(550.0, 1700.0, 2700.0),
    )

    estimate = estimate_live_resonance(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
    )

    assert "experimental" in estimate.reasons
    assert estimate.confidence == "low"


def test_live_resonance_rejects_invalid_input() -> None:
    with pytest.raises(ValueError, match="integer"):
        estimate_live_resonance(np.zeros(100), sample_rate_hz=True)
    with pytest.raises(ValueError, match="mono"):
        estimate_live_resonance(np.zeros((2, 100)), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="finite"):
        estimate_live_resonance(np.array([0.0, np.nan]), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="formant_ceiling_hz"):
        estimate_live_resonance(np.zeros(100), sample_rate_hz=16_000, formant_ceiling_hz=0.0)
    with pytest.raises(ValueError, match="min_voiced_frames"):
        estimate_live_resonance(np.zeros(100), sample_rate_hz=16_000, min_voiced_frames=2.5)
