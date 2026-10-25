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


def test_extract_ltas_measures_returns_none_on_praat_error() -> None:
    """A non-Sound argument forces a PraatError; helper degrades to None."""

    class _BoomSound:
        sampling_frequency = 44_100.0

    assert extract_ltas_measures(_BoomSound()) is None  # type: ignore[arg-type]


def test_extract_ltas_measures_slope_returns_none_when_polyfit_yields_nan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A NaN slope from numpy must short-circuit to None instead of
    propagating a non-finite scalar through to VoiceQualityResult."""
    import vocal_analyzer.engine.voice_quality_primitives as primitives

    monkeypatch.setattr(primitives.np, "polyfit", lambda *_args, **_kwargs: (float("nan"), 0.0))
    measures = extract_ltas_measures(_white_noise_sound(seed=7))
    assert measures is not None
    assert measures.spectral_slope_db_per_oct is None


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


def test_extract_ltas_measures_slope_returns_none_below_min_bins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If the in-band bin count drops below _MIN_SLOPE_BINS the slope
    must short-circuit to None instead of attempting a brittle fit on
    too few samples. Lock the contract so a refactor can't loosen the
    floor without flipping a test."""
    import vocal_analyzer.engine.voice_quality_primitives as primitives

    monkeypatch.setattr(primitives, "_MIN_SLOPE_BINS", 10_000)
    measures = extract_ltas_measures(_white_noise_sound(seed=11))
    assert measures is not None
    assert measures.spectral_slope_db_per_oct is None


def test_extract_ltas_measures_returns_none_when_to_ltas_raises_praat_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The TypeError path is covered by the bogus-Sound test above; this
    one exercises the matching parselmouth.PraatError arm of the same
    except clause."""
    import vocal_analyzer.engine.voice_quality_primitives as primitives

    def _raise_praat(*_args, **_kwargs) -> None:
        raise parselmouth.PraatError("simulated To Ltas failure")

    monkeypatch.setattr(primitives.praat, "call", _raise_praat)
    assert extract_ltas_measures(_white_noise_sound(seed=12)) is None


def test_ltas_spectral_slope_pins_reference_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the LTAS spectral-slope fit to a hand-derived reference value.

    The slope is a least-squares fit of the in-band dB values against
    log2(frequency). Existing tests only exercise the None short-circuits
    (NaN fit, too-few bins); nothing pins the fitted number, so a change to the
    frequency basis (e.g. log10 vs log2) or the sign convention would pass CI.
    Feed 10 known (frequency, dB) bins through a fake praat.call; the slope,
    computed independently via numpy polyfit over log2 frequencies, is -4.51
    dB/octave.
    """
    import vocal_analyzer.engine.voice_quality_primitives as primitives

    freqs = [100.0, 200.0, 400.0, 600.0, 900.0, 1300.0, 1800.0, 2500.0, 3400.0, 4600.0]
    db_values = [-20.0, -23.0, -26.0, -28.0, -31.0, -33.0, -36.0, -39.0, -42.0, -45.0]

    def fake_call(_ltas: object, command: str, *args: object) -> object:
        if command == "Get number of bins":
            return len(freqs)
        if command == "Get frequency from bin number":
            return freqs[int(args[0]) - 1]
        if command == "Get value in bin":
            return db_values[int(args[0]) - 1]
        raise AssertionError(f"unexpected praat command {command!r}")

    monkeypatch.setattr(primitives.praat, "call", fake_call)

    slope = primitives._ltas_spectral_slope(object(), nyquist_hz=22_050.0)

    assert slope == pytest.approx(-4.51)
