"""Tests for the long-term average spectrum (LTAS) voice-quality measures."""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.voice_quality import (
    extract_ltas_measures,
)


def _low_band_harmonic_sound(sr: int = 44_100, duration: float = 1.0) -> parselmouth.Sound:
    """Sound with energy concentrated in 200-800 Hz; mimics low-band-dominant voice."""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = sum(np.sin(2 * np.pi * f * t) for f in (200.0, 400.0, 600.0, 800.0))
    return parselmouth.Sound(samples / 4.0, sampling_frequency=sr)


def _high_band_harmonic_sound(sr: int = 44_100, duration: float = 1.0) -> parselmouth.Sound:
    """Sound with energy concentrated in 3-5 kHz; mimics high-band-dominant noise."""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = sum(np.sin(2 * np.pi * f * t) for f in (3000.0, 3500.0, 4000.0, 4500.0))
    return parselmouth.Sound(samples / 4.0, sampling_frequency=sr)


def _white_noise_sound(sr: int = 44_100, duration: float = 1.0, seed: int = 0) -> parselmouth.Sound:
    rng = np.random.default_rng(seed)
    samples = rng.normal(0, 0.5, int(sr * duration))
    return parselmouth.Sound(samples, sampling_frequency=sr)


def test_extract_ltas_measures_white_noise_is_near_zero() -> None:
    """Flat-spectrum noise: alpha ratio and slope should sit near 0."""
    measures = extract_ltas_measures(_white_noise_sound(seed=42))

    assert measures is not None
    assert measures.alpha_ratio_db is not None
    assert measures.spectral_slope_db_per_oct is not None
    # Tolerances reflect finite-sample variability of one realization.
    assert abs(measures.alpha_ratio_db) < 3.0
    assert abs(measures.spectral_slope_db_per_oct) < 3.0


def test_extract_ltas_measures_low_band_drives_alpha_ratio_negative() -> None:
    """Energy concentrated below 1 kHz: alpha ratio strongly negative."""
    measures = extract_ltas_measures(_low_band_harmonic_sound())

    assert measures is not None
    assert measures.alpha_ratio_db is not None
    assert measures.alpha_ratio_db < -10.0
    assert measures.spectral_slope_db_per_oct is not None
    assert measures.spectral_slope_db_per_oct < -3.0


def test_extract_ltas_measures_high_band_drives_alpha_ratio_positive() -> None:
    """Energy concentrated above 2 kHz: alpha ratio positive, slope positive."""
    measures = extract_ltas_measures(_high_band_harmonic_sound())

    assert measures is not None
    assert measures.alpha_ratio_db is not None
    assert measures.alpha_ratio_db > 10.0
    assert measures.spectral_slope_db_per_oct is not None
    assert measures.spectral_slope_db_per_oct > 3.0


def test_extract_ltas_measures_hammarberg_sign_flips_with_band() -> None:
    """Low-band-dominant sound has positive Hammarberg; high-band flips it."""
    low = extract_ltas_measures(_low_band_harmonic_sound())
    high = extract_ltas_measures(_high_band_harmonic_sound())

    assert low is not None and low.hammarberg_index_db is not None
    assert high is not None and high.hammarberg_index_db is not None
    assert low.hammarberg_index_db > 10.0
    assert high.hammarberg_index_db < -10.0


def test_extract_ltas_measures_low_sample_rate_caps_high_band_measures() -> None:
    """At 8 kHz Nyquist=4 kHz so the 2-5 kHz band exceeds Nyquist; alpha
    ratio and Hammarberg both go None while the slope still reports."""
    measures = extract_ltas_measures(_white_noise_sound(sr=8_000, duration=1.0, seed=1))

    assert measures is not None
    assert measures.alpha_ratio_db is None
    assert measures.hammarberg_index_db is None
    assert measures.spectral_slope_db_per_oct is not None


def test_ltas_withholds_an_incomplete_band():
    assert extract_ltas_measures(parselmouth.Sound(np.ones(20), 16000)) is None


def test_ltas_measures_rejects_non_finite_field() -> None:
    """The frozen dataclass enforces finiteness on construction so a
    future producer cannot bypass the invariant."""
    from vocal_analyzer.engine.voice_quality import LtasMeasures

    with pytest.raises(ValueError, match="must be finite"):
        LtasMeasures(
            alpha_ratio_db=float("nan"),
            hammarberg_index_db=None,
            spectral_slope_db_per_oct=None,
        )
