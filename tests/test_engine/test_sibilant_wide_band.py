"""Wide-band (1-11 kHz) sibilant moments measured from the recording's own sample rate."""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_sound
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.sibilant_stage import (
    extract_sibilant_moments,
    extract_sibilant_moments_phone_gated,
    extract_sibilant_moments_word_gated,
)
from vocal_analyzer.models.results import SibilantResult
from vocal_analyzer.models.sibilant_moments import SibilantBandMoments
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment

RATE = 44_100


def _band_noise(
    bands: list[tuple[float, float]], *, duration_s: float = 1.0, seed: int = 1467
) -> np.ndarray:
    """Noise whose spectrum is flat, at one level, inside each band and zero outside."""
    rng = np.random.default_rng(seed)
    n = int(duration_s * RATE)
    freqs = np.fft.rfftfreq(n, 1.0 / RATE)
    spectrum = np.exp(2j * np.pi * rng.random(len(freqs)))
    inside = np.zeros(len(freqs), dtype=bool)
    for low, high in bands:
        inside |= (freqs >= low) & (freqs <= high)
    signal = np.fft.irfft(np.where(inside, spectrum, 0), n)
    return 0.3 * signal / np.max(np.abs(signal))


def _sound(samples: np.ndarray, rate: int = RATE) -> parselmouth.Sound:
    return parselmouth.Sound(samples, sampling_frequency=rate)


def _no_voicing() -> VoicedFrameInfo:
    return VoicedFrameInfo(
        voiced_times=np.array([]), voiced_mask=np.array([], dtype=bool), total_frames=0
    )


def _energy(sound: parselmouth.Sound) -> SibilantResult:
    result = extract_sibilant_moments(sound, _no_voicing(), source_sound=sound)
    assert result is not None
    return result


def test_flat_4_to_10_khz_noise_centers_at_7_khz_over_the_wide_band() -> None:
    # Flat power from 4 to 10 kHz has its center of gravity at (4000 + 10000) / 2.
    result = _energy(_sound(_band_noise([(4_000.0, 10_000.0)])))

    assert result.wide_band is not None
    assert result.wide_band.band_low_hz == 1_000.0
    assert result.wide_band.band_high_hz == 11_000.0
    assert result.wide_band.center_of_gravity_hz == pytest.approx(7_000.0, abs=150.0)


def test_wide_band_moments_agree_within_one_percent_at_22_05_khz() -> None:
    source = _sound(_band_noise([(4_000.0, 10_000.0)]))
    at_44k = _energy(source).wide_band
    at_22k = _energy(source.resample(22_050, 50)).wide_band

    assert at_44k is not None and at_22k is not None
    assert at_22k.center_of_gravity_hz == pytest.approx(at_44k.center_of_gravity_hz, rel=0.01)


def test_a_16_khz_source_has_no_wide_band_moments() -> None:
    result = _energy(_sound(_band_noise([(4_000.0, 10_000.0)])).resample(16_000, 50))

    assert result.wide_band is None
    assert "wide_band" not in result.to_dict()


def test_energy_above_8_khz_moves_only_the_wide_band_value() -> None:
    # Equal power in 4.5-5.5 kHz and 9-10 kHz. 1-8 kHz sees only the lower band, centered
    # at 5000 Hz; 1-11 kHz sees both, centered at (5000 + 9500) / 2 = 7250 Hz, 2250 Hz
    # higher. Its spread is sqrt(1000**2 / 12 + 2250**2) = 2268 Hz.
    result = _energy(_sound(_band_noise([(4_500.0, 5_500.0), (9_000.0, 10_000.0)])))

    assert result.wide_band is not None
    assert result.center_of_gravity_hz == pytest.approx(5_000.0, abs=100.0)
    assert result.wide_band.center_of_gravity_hz == pytest.approx(7_250.0, abs=150.0)
    assert result.wide_band.center_of_gravity_hz - result.center_of_gravity_hz == pytest.approx(
        2_250.0, abs=150.0
    )
    assert result.wide_band.spread_hz == pytest.approx(2_268.0, abs=100.0)


def test_wide_band_leaves_the_1_to_8_khz_result_unchanged() -> None:
    sound = _sound(_band_noise([(4_500.0, 5_500.0), (9_000.0, 10_000.0)]))
    without = extract_sibilant_moments(sound, _no_voicing())
    with_wide = _energy(sound)

    assert without is not None and without.wide_band is None
    assert with_wide.wide_band is not None
    assert with_wide.to_dict() == without.to_dict() | {"wide_band": with_wide.wide_band.to_dict()}


def test_gated_extractors_carry_the_same_wide_band_moments() -> None:
    sound = _sound(_band_noise([(4_000.0, 10_000.0)]))
    words = [TranscriptSegment(text="sss", start=0.0, end=1.0)]
    phones = [PhoneSegment(label="S", start=0.0, end=1.0)]

    word = extract_sibilant_moments_word_gated(sound, _no_voicing(), words, source_sound=sound)
    phone = extract_sibilant_moments_phone_gated(sound, _no_voicing(), phones, source_sound=sound)

    assert word.result is not None and phone.result is not None
    assert word.result.wide_band == _energy(sound).wide_band
    assert phone.result.wide_band == _energy(sound).wide_band


def _voiced_then_frication(rate: int) -> parselmouth.Sound:
    t = np.arange(RATE) / RATE
    tone = 0.3 * np.sin(2 * np.pi * 200.0 * t)
    sound = _sound(np.concatenate([tone, _band_noise([(4_500.0, 5_500.0), (9_000.0, 10_000.0)])]))
    return sound if rate == RATE else sound.resample(rate, 50)


@pytest.mark.parametrize("preprocess", [True, False])
def test_analysis_measures_wide_band_from_the_recording_rate(preprocess: bool) -> None:
    result = analyze_sound(_voiced_then_frication(RATE), AnalysisConfig(preprocess=preprocess))

    assert result.sibilants is not None
    assert result.sibilants.wide_band is not None
    assert result.sibilants.center_of_gravity_hz == pytest.approx(5_000.0, abs=100.0)
    assert result.sibilants.wide_band.center_of_gravity_hz == pytest.approx(7_250.0, abs=150.0)
    assert result.analysis_method_version["sibilants.wide_band.center_of_gravity_hz"] == "1"


def test_analysis_of_a_16_khz_recording_has_no_wide_band() -> None:
    result = analyze_sound(_voiced_then_frication(16_000))

    assert result.sibilants is not None
    assert result.sibilants.wide_band is None


def test_stored_wide_band_round_trips() -> None:
    result = _energy(_sound(_band_noise([(4_000.0, 10_000.0)])))

    assert SibilantResult.from_dict(result.to_dict()) == result


def test_malformed_stored_wide_band_drops_only_the_wide_band() -> None:
    payload = {
        "center_of_gravity_hz": 6_000.0,
        "spread_hz": 900.0,
        "skewness": 0.1,
        "kurtosis": 2.5,
        "segment_count": 2,
        "total_duration_s": 0.2,
        "wide_band": {"center_of_gravity_hz": "bad"},
    }

    restored = SibilantResult.from_dict(payload)

    assert restored is not None
    assert restored.center_of_gravity_hz == 6_000.0
    assert restored.wide_band is None


@pytest.mark.parametrize(("low", "high"), [(1_000.0, 1_000.0), (-1.0, 11_000.0)])
def test_band_moments_reject_an_empty_or_negative_band(low: float, high: float) -> None:
    with pytest.raises(ValueError, match="band must satisfy"):
        SibilantBandMoments(7_000.0, 1_700.0, 0.0, 1.8, low, high)
