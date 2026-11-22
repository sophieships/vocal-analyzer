"""Tests for heuristic sibilant detection."""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from tests.helpers.streaming_audio import fricative_like_noise
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.sibilant_stage import (
    _is_sibilant_word,
    extract_sibilant_moments,
    extract_sibilant_moments_phone_gated,
    extract_sibilant_moments_word_gated,
)
from vocal_analyzer.engine.sibilants import (
    SibilantCandidateFrame,
    SibilantFrameSpectralView,
    decide_sibilant_candidate_frame,
    detect_sibilant_candidate_frames,
    form_sibilant_segments,
    sibilant_spectral_moments,
)
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment


def _sound(samples: np.ndarray, sample_rate: int = 44_100) -> parselmouth.Sound:
    return parselmouth.Sound(samples.astype(float), sampling_frequency=sample_rate)


def _tone(freq_hz: float, *, duration_s: float = 0.3, sample_rate: int = 44_100) -> np.ndarray:
    t = np.arange(int(duration_s * sample_rate)) / sample_rate
    return 0.25 * np.sin(2 * np.pi * freq_hz * t)


def _voiced_info(times: np.ndarray | None = None) -> VoicedFrameInfo:
    voiced_times = np.array([]) if times is None else times
    return VoicedFrameInfo(
        voiced_times=voiced_times,
        voiced_mask=np.array([], dtype=bool),
        total_frames=0,
    )


def _candidate(
    start: float,
    *,
    end: float | None = None,
    cog_hz: float = 6_500.0,
) -> SibilantCandidateFrame:
    resolved_end = start + 0.025 if end is None else end
    return SibilantCandidateFrame(
        start_time=start,
        end_time=resolved_end,
        center_time=(start + resolved_end) / 2,
        center_of_gravity_hz=cog_hz,
        spread_hz=700.0,
        skewness=0.1,
        kurtosis=2.5,
        high_band_ratio=0.8,
        high_band_db_relative=-3.0,
        zero_crossing_rate=6_000.0,
    )


def test_detect_candidate_frames_finds_high_frequency_frication() -> None:
    frames = detect_sibilant_candidate_frames(_sound(_tone(6_500.0)), _voiced_info())

    assert frames
    assert all(frame.center_of_gravity_hz > 5_000.0 for frame in frames)
    assert all(frame.high_band_ratio > 0.5 for frame in frames)
    assert all(frame.zero_crossing_rate > 3_000.0 for frame in frames)


def test_detect_candidate_frames_rejects_silence() -> None:
    samples = np.zeros(44_100 // 2)

    assert detect_sibilant_candidate_frames(_sound(samples), _voiced_info()) == []


def test_detect_candidate_frames_rejects_low_band_signal() -> None:
    frames = detect_sibilant_candidate_frames(_sound(_tone(2_500.0)), _voiced_info())

    assert frames == []


def test_detect_candidate_frames_rejects_voiced_tone() -> None:
    frames = detect_sibilant_candidate_frames(_sound(_tone(200.0)), _voiced_info())

    assert frames == []


def test_detect_candidate_frames_rejects_low_sample_rate() -> None:
    samples = _tone(6_000.0, sample_rate=12_000)

    assert (
        detect_sibilant_candidate_frames(
            _sound(samples, sample_rate=12_000),
            _voiced_info(),
        )
        == []
    )


def test_detect_candidate_frames_respects_voiced_frame_gating() -> None:
    samples = _tone(6_500.0)
    voiced_times = np.arange(0.0, 0.3, 0.01)

    assert detect_sibilant_candidate_frames(_sound(samples), _voiced_info(voiced_times)) == []


def test_detect_candidate_frames_rejects_low_band_dominant_mix() -> None:
    sample_rate = 44_100
    t = np.arange(int(0.3 * sample_rate)) / sample_rate
    samples = 0.5 * np.sin(2 * np.pi * 1_000 * t) + 0.02 * np.sin(2 * np.pi * 6_000 * t)

    assert detect_sibilant_candidate_frames(_sound(samples), _voiced_info()) == []


@pytest.mark.parametrize("sigma", [0.015, 0.03, 0.06])
def test_detect_candidate_frames_rejects_white_noise_at_16khz(sigma: float) -> None:
    # At 16 kHz white noise puts half its power in the 4-8 kHz band, so the
    # high-band ratio alone admits about half of its frames (#565).
    rng = np.random.default_rng(565)
    samples = rng.normal(0.0, sigma, size=16_000)

    assert detect_sibilant_candidate_frames(_sound(samples, 16_000), _voiced_info()) == []


def test_detect_candidate_frames_finds_band_limited_noise_at_16khz() -> None:
    fixture = fricative_like_noise(sample_rate_hz=16_000, duration_s=0.3, amplitude=0.4)

    frames = detect_sibilant_candidate_frames(
        _sound(fixture.samples.astype(float), 16_000), _voiced_info()
    )

    # 0.3 s at 16 kHz holds (4800 - 400) // 160 + 1 = 28 frames; all are accepted.
    assert len(frames) == 28


def _two_level_view(high_level: float) -> SibilantFrameSpectralView:
    # Three 1-4 kHz bins at power 1 and three 4-8 kHz bins at high_level x:
    # the 1-8 kHz flatness is sqrt(x) / ((1 + x) / 2).
    return SibilantFrameSpectralView(
        start_time=0.0,
        end_time=0.025,
        center_time=0.0125,
        freqs=np.array([1_000.0, 2_000.0, 3_000.0, 5_000.0, 6_000.0, 7_000.0]),
        power=np.array([1.0, 1.0, 1.0, high_level, high_level, high_level]),
        high_power=3 * high_level,
        total_power=3 + 3 * high_level,
        zero_crossing_rate=6_000.0,
    )


def test_decide_candidate_frame_accepts_flatness_just_below_threshold() -> None:
    # x = 18: flatness 2 * 4.2426 / 19 = 0.4466.
    view = _two_level_view(18.0)

    candidate = decide_sibilant_candidate_frame(
        view, peak_high_power=view.high_power, voiced_times=np.array([])
    )

    assert candidate is not None


def test_decide_candidate_frame_rejects_flatness_just_above_threshold() -> None:
    # x = 17: flatness 2 * 4.1231 / 18 = 0.4581.
    view = _two_level_view(17.0)

    candidate = decide_sibilant_candidate_frame(
        view, peak_high_power=view.high_power, voiced_times=np.array([])
    )

    assert candidate is None


def test_detect_candidate_frames_drops_frames_below_peak_db() -> None:
    sample_rate = 44_100
    samples = _tone(6_500.0, duration_s=0.3, sample_rate=sample_rate)
    half = len(samples) // 2
    samples[half:] *= 0.001

    frames = detect_sibilant_candidate_frames(_sound(samples), _voiced_info())

    assert frames
    assert all(frame.start_time < 0.15 for frame in frames)


def test_form_sibilant_segments_merges_contiguous_frames() -> None:
    segments = form_sibilant_segments(
        [
            _candidate(0.000),
            _candidate(0.010),
            _candidate(0.020),
        ]
    )

    assert len(segments) == 1
    assert segments[0].start_time == 0.0
    assert segments[0].end_time == 0.045


def test_form_sibilant_segments_accepts_duration_exactly_at_threshold() -> None:
    segments = form_sibilant_segments([_candidate(0.000, end=0.040)])

    assert len(segments) == 1
    assert segments[0].end_time == 0.040


def test_form_sibilant_segments_rejects_duration_just_below_threshold() -> None:
    assert form_sibilant_segments([_candidate(0.000, end=0.039)]) == []


def test_form_sibilant_segments_merges_gap_exactly_at_threshold() -> None:
    segments = form_sibilant_segments(
        [
            _candidate(0.000, end=0.025),
            _candidate(0.035, end=0.060),
        ]
    )

    assert len(segments) == 1


def test_form_sibilant_segments_splits_gap_just_above_threshold() -> None:
    segments = form_sibilant_segments(
        [
            _candidate(0.000, end=0.050),
            _candidate(0.061, end=0.110),
        ]
    )

    assert len(segments) == 2


def test_form_sibilant_segments_rejects_non_s_only_candidates() -> None:
    frames = [
        _candidate(0.000, cog_hz=3_800.0),
        _candidate(0.010, cog_hz=4_000.0),
        _candidate(0.020, cog_hz=4_200.0),
    ]

    assert form_sibilant_segments(frames) == []


def test_form_sibilant_segments_accepts_median_cog_exactly_at_threshold() -> None:
    frames = [
        _candidate(0.000, end=0.025, cog_hz=4_500.0),
        _candidate(0.015, end=0.040, cog_hz=4_500.0),
    ]

    assert len(form_sibilant_segments(frames)) == 1


def test_form_sibilant_segments_rejects_median_cog_just_below_threshold() -> None:
    frames = [
        _candidate(0.000, end=0.025, cog_hz=4_499.0),
        _candidate(0.015, end=0.040, cog_hz=4_499.0),
    ]

    assert form_sibilant_segments(frames) == []


def test_extract_sibilant_moments_returns_finite_rounded_result() -> None:
    result = extract_sibilant_moments(_sound(_tone(6_500.0)), _voiced_info())

    assert result is not None
    assert result.method == "energy"
    assert result.segment_count == 1
    assert result.total_duration_s > 0
    assert result.center_of_gravity_hz == round(result.center_of_gravity_hz, 1)
    assert result.spread_hz == round(result.spread_hz, 1)
    assert result.skewness == round(result.skewness, 3)
    assert result.kurtosis == round(result.kurtosis, 3)
    assert np.isfinite(result.center_of_gravity_hz)
    assert np.isfinite(result.spread_hz)
    assert np.isfinite(result.skewness)
    assert np.isfinite(result.kurtosis)


def test_extract_sibilant_moments_orders_narrowband_cog() -> None:
    lower = extract_sibilant_moments(_sound(_tone(5_500.0)), _voiced_info())
    higher = extract_sibilant_moments(_sound(_tone(7_500.0)), _voiced_info())

    assert lower is not None
    assert higher is not None
    assert higher.center_of_gravity_hz > lower.center_of_gravity_hz


def test_extract_sibilant_moments_returns_none_for_non_s_frication() -> None:
    result = extract_sibilant_moments(_sound(_tone(3_800.0)), _voiced_info())

    assert result is None


def test_spectral_center_of_gravity_symmetric_spectrum() -> None:
    freqs = np.array([4_000.0, 8_000.0])
    power = np.array([1.0, 1.0])

    result = sibilant_spectral_moments(freqs, power, 1_000.0, 11_000.0)

    assert result is not None
    cog, spread, skewness, kurtosis = result
    assert cog == pytest.approx(6_000.0, abs=1e-6)
    assert spread == pytest.approx(2_000.0, abs=1e-6)
    assert skewness == pytest.approx(0.0, abs=1e-9)
    assert kurtosis == pytest.approx(1.0, abs=1e-9)


def test_spectral_center_of_gravity_high_tail_yields_positive_skew() -> None:
    freqs = np.array([4_000.0, 5_000.0, 10_000.0])
    power = np.array([2.0, 2.0, 1.0])

    result = sibilant_spectral_moments(freqs, power, 1_000.0, 11_000.0)

    assert result is not None
    cog, _, skewness, _ = result
    assert cog == pytest.approx(5_600.0, abs=1e-6)
    assert skewness > 0.0


def test_spectral_center_of_gravity_low_tail_yields_negative_skew() -> None:
    freqs = np.array([2_000.0, 7_000.0, 8_000.0])
    power = np.array([1.0, 2.0, 2.0])

    result = sibilant_spectral_moments(freqs, power, 1_000.0, 11_000.0)

    assert result is not None
    _, _, skewness, _ = result
    assert skewness < 0.0


def test_spectral_center_of_gravity_returns_none_for_zero_variance() -> None:
    freqs = np.array([6_000.0])
    power = np.array([1.0])

    assert sibilant_spectral_moments(freqs, power, 1_000.0, 11_000.0) is None


# ── Word-gated path ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["kiss", "Zone", "has", "cats", "Ms.", " snakes ", "measure"],
)
def test_is_sibilant_word_accepts_s_and_z_words(text: str) -> None:
    assert _is_sibilant_word(text) is True


@pytest.mark.parametrize(
    "text",
    ["cat", "ship", "push", "city", "", "   ", "!!!", "shh"],
)
def test_is_sibilant_word_rejects_non_sibilant_or_palatal(text: str) -> None:
    assert _is_sibilant_word(text) is False


def _seg(text: str, start: float, end: float) -> TranscriptSegment:
    return TranscriptSegment(text=text, start=start, end=end)


def test_extract_sibilant_moments_word_gated_inside_matching_window() -> None:
    sound = _sound(_tone(6_500.0))
    word_intervals = [_seg("kiss", 0.05, 0.25)]

    outcome = extract_sibilant_moments_word_gated(sound, _voiced_info(), word_intervals)

    assert outcome.reason == "ok"
    assert outcome.result is not None
    assert outcome.result.method == "word_gated"
    assert outcome.result.segment_count >= 1


def test_extract_sibilant_moments_word_gated_returns_no_sibilant_words() -> None:
    sound = _sound(_tone(6_500.0))
    word_intervals = [_seg("cat", 0.0, 0.3), _seg("ship", 0.0, 0.3)]

    outcome = extract_sibilant_moments_word_gated(sound, _voiced_info(), word_intervals)

    assert outcome.reason == "no_sibilant_words"
    assert outcome.result is None


def test_extract_sibilant_moments_word_gated_returns_no_frames_when_off_band() -> None:
    sound = _sound(_tone(2_500.0))
    word_intervals = [_seg("sass", 0.0, 0.3)]

    outcome = extract_sibilant_moments_word_gated(sound, _voiced_info(), word_intervals)

    assert outcome.reason == "no_frames_detected"
    assert outcome.result is None


def test_extract_sibilant_moments_word_gated_excludes_frames_outside_window() -> None:
    sound = _sound(_tone(6_500.0))
    # All sibilant energy is in the first 0.3 s; window covers a later range.
    word_intervals = [_seg("snake", 0.5, 0.9)]

    outcome = extract_sibilant_moments_word_gated(sound, _voiced_info(), word_intervals)

    assert outcome.reason == "no_frames_detected"
    assert outcome.result is None


def test_extract_sibilant_moments_word_gated_rejects_zero_length_segments() -> None:
    sound = _sound(_tone(6_500.0))
    word_intervals = [_seg("sass", 0.1, 0.1)]

    outcome = extract_sibilant_moments_word_gated(sound, _voiced_info(), word_intervals)

    assert outcome.reason == "no_sibilant_words"
    assert outcome.result is None


def test_extract_sibilant_moments_phone_gated_inside_s_phone() -> None:
    sound = _sound(_tone(6_500.0))
    phones = [PhoneSegment(label="S", start=0.05, end=0.25, word_text="sip")]

    outcome = extract_sibilant_moments_phone_gated(sound, _voiced_info(), phones)

    assert outcome.reason == "ok"
    assert outcome.result is not None
    assert outcome.result.method == "phone_gated"


def test_extract_sibilant_moments_phone_gated_ignores_non_sibilant_phone() -> None:
    sound = _sound(_tone(6_500.0))
    phones = [PhoneSegment(label="IH", start=0.05, end=0.25, word_text="sip")]

    outcome = extract_sibilant_moments_phone_gated(sound, _voiced_info(), phones)

    assert outcome.reason == "no_sibilant_phones"
    assert outcome.result is None


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("S0", True),
        (" z1 ", True),
        ("s-closure", False),
        ("SH", False),
        ("ʃ", False),
    ],
)
def test_is_sibilant_phone_normalizes_backend_labels(label: str, expected: bool) -> None:
    from vocal_analyzer.engine.sibilant_stage import _is_sibilant_phone

    assert _is_sibilant_phone(label) is expected


def test_extract_sibilant_moments_phone_gated_returns_phone_frame_reason() -> None:
    sound = _sound(_tone(2_500.0))
    phones = [PhoneSegment(label="S", start=0.0, end=0.3)]

    outcome = extract_sibilant_moments_phone_gated(sound, _voiced_info(), phones)

    assert outcome.reason == "no_sibilant_frames_in_phones"
    assert outcome.result is None


@pytest.mark.parametrize("sample_rate", [16_000, 22_050, 44_100, 48_000])
def test_sibilants_use_identical_signal_with_or_without_preprocessing(sample_rate):
    from vocal_analyzer.engine.audio import preprocess_audio

    # Broad frication spanning the anti-alias transition and the old 8-11 kHz
    # extra band exposes both bandwidth and resampling differences.
    rng = np.random.default_rng(532)
    samples = rng.normal(size=sample_rate)
    spectrum = np.fft.rfft(samples)
    freqs = np.fft.rfftfreq(len(samples), 1 / sample_rate)
    spectrum[(freqs < 4500) | (freqs > 10500)] = 0
    sound = _sound(np.fft.irfft(spectrum, n=len(samples)), sample_rate)
    direct = extract_sibilant_moments(sound, _voiced_info())
    preprocessed = extract_sibilant_moments(preprocess_audio(sound), _voiced_info())
    assert direct is not None
    assert direct == preprocessed
    assert 4500 < direct.center_of_gravity_hz < 8000


def test_fixed_moment_band_excludes_energy_above_8khz():
    from vocal_analyzer.engine.sibilants import MOMENT_BAND_HIGH_HZ, MOMENT_BAND_LOW_HZ

    freqs = np.array([2000.0, 5000.0, 7000.0, 9000.0, 11000.0])
    power = np.array([1.0, 2.0, 3.0, 100.0, 100.0])
    assert sibilant_spectral_moments(freqs, power, MOMENT_BAND_LOW_HZ, MOMENT_BAND_HIGH_HZ) == (
        sibilant_spectral_moments(freqs[:3], power[:3], 1000.0, 8000.0)
    )
