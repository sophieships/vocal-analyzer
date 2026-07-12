"""Tests for pitch extraction."""

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.pitch import (
    _adaptive_pitch_bounds,
    _std_dev_semitones,
    extract_pitch,
    extract_pitch_frame_track,
)


def test_pitch_200hz_sine(sine_200hz: parselmouth.Sound):
    result, _voiced_info = extract_pitch(sine_200hz)
    # A 200 Hz sine should be detected near 200 Hz
    assert 195 < result.median < 205
    assert 195 < result.mean < 205
    assert result.percentage_voiced > 0.5


def test_pitch_120hz_sine(sine_120hz: parselmouth.Sound):
    result, _voiced_info = extract_pitch(sine_120hz)
    assert 115 < result.median < 125
    assert result.percentage_voiced > 0.5


def test_pitch_silence(silence: parselmouth.Sound):
    result, voiced_info = extract_pitch(silence)
    assert result.median == 0.0
    assert result.percentage_voiced == 0.0
    assert result.std_dev_semitones is None
    assert result.p5_hz is None
    assert result.p25_hz is None
    assert result.p75_hz is None
    assert result.p95_hz is None
    assert result.iqr_hz is None
    assert result.pitch_dynamism_quotient is None
    assert len(voiced_info.voiced_times) == 0


def test_pitch_distribution_stats_preserve_percentile_ordering(
    sine_200hz: parselmouth.Sound,
):
    """The F0 distribution stats must satisfy p5 <= p25 <= median <= p75 <= p95
    and produce a non-negative IQR and PDQ."""
    result, _voiced_info = extract_pitch(sine_200hz, adaptive=False)

    assert result.p5_hz is not None
    assert result.p25_hz is not None
    assert result.p75_hz is not None
    assert result.p95_hz is not None
    assert result.iqr_hz is not None
    assert result.pitch_dynamism_quotient is not None

    assert result.p5_hz <= result.p25_hz <= result.median
    assert result.median <= result.p75_hz <= result.p95_hz
    assert result.iqr_hz == pytest.approx(result.p75_hz - result.p25_hz, abs=0.05)
    assert result.iqr_hz >= 0.0
    # PDQ is std_dev / mean for positive-mean recordings.
    assert result.pitch_dynamism_quotient >= 0.0


def test_p5_hz_excludes_creak_outliers():
    """5th percentile (Leyns 2024 habitual lower limit) should ignore
    occasional creak frames that dominate the raw min."""
    sr = 16_000
    # 3 s of stable 200 Hz tone followed by a 200 ms 90 Hz "creak"
    # tail. The raw min should drop to ~90 Hz, but the 5th percentile
    # should stay closer to 200 Hz because the creak is well under 5%
    # of total voiced frames (~6% of duration → with smoothing the
    # tail is captured but the percentile excludes most of it).
    # Adaptive pitch is disabled because its first-pass narrowing
    # would clip the creak band entirely and defeat the test premise.
    duration_main = 3.0
    duration_creak = 0.2
    t_main = np.linspace(0, duration_main, int(sr * duration_main), endpoint=False)
    t_creak = np.linspace(0, duration_creak, int(sr * duration_creak), endpoint=False)
    main = 0.4 * np.sin(2 * np.pi * 200 * t_main)
    creak = 0.4 * np.sin(2 * np.pi * 90 * t_creak)
    samples = np.concatenate((main, creak))
    sound = parselmouth.Sound(samples, sampling_frequency=sr)

    result, _voiced_info = extract_pitch(sound, adaptive=False)

    assert result.p5_hz is not None
    # Raw min reflects the 90 Hz creak tail.
    assert result.min < 110
    # 5th percentile excludes the tail and stays well above the creak.
    assert result.p5_hz > result.min
    assert result.p5_hz > 150


def test_voiced_info_has_times(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    assert len(voiced_info.voiced_times) > 0
    assert voiced_info.total_frames > 0


def test_frame_track_times_match_per_frame_praat_calls(sine_200hz: parselmouth.Sound):
    """pitch.xs() must equal the old per-frame get_time_from_frame_number loop."""
    track = extract_pitch_frame_track(sine_200hz, adaptive=False)

    pitch = sine_200hz.to_pitch_ac(
        pitch_floor=track.effective_floor_hz,
        pitch_ceiling=track.effective_ceiling_hz,
        very_accurate=True,
    )
    expected = np.array(
        [pitch.get_time_from_frame_number(i + 1) for i in range(pitch.n_frames)]
    )

    assert track.times_s.shape == expected.shape
    np.testing.assert_allclose(track.times_s, expected)


# --- Adaptive pitch extraction tests ---


def test_adaptive_pitch_narrows_bounds_for_200hz(sine_200hz: parselmouth.Sound):
    result, _ = extract_pitch(sine_200hz, adaptive=True)
    assert result.effective_floor_hz is not None
    assert result.effective_ceiling_hz is not None
    # Bounds should narrow around 200 Hz — floor well below, ceiling above
    assert result.effective_floor_hz < 200
    assert result.effective_ceiling_hz > 200


def test_adaptive_pitch_narrows_bounds_for_120hz(sine_120hz: parselmouth.Sound):
    result, _ = extract_pitch(sine_120hz, adaptive=True)
    assert result.effective_floor_hz is not None
    assert result.effective_ceiling_hz is not None
    assert result.effective_floor_hz < 120
    assert result.effective_ceiling_hz > 120


def test_adaptive_pitch_silence_falls_back_to_defaults(silence: parselmouth.Sound):
    result, _ = extract_pitch(silence, adaptive=True)
    assert result.effective_floor_hz == 75.0
    assert result.effective_ceiling_hz == 600.0


def test_adaptive_false_uses_provided_bounds(sine_200hz: parselmouth.Sound):
    result, _ = extract_pitch(sine_200hz, adaptive=False)
    assert result.effective_floor_hz == 75.0
    assert result.effective_ceiling_hz == 600.0


def test_explicit_bounds_skip_adaptive(sine_200hz: parselmouth.Sound):
    result, _ = extract_pitch(sine_200hz, pitch_floor=100.0, pitch_ceiling=400.0, adaptive=True)
    # Explicit overrides should be used directly, not the adaptive ones
    assert result.effective_floor_hz == 100.0
    assert result.effective_ceiling_hz == 400.0


def test_adaptive_bounds_helper_returns_reasonable_range(sine_200hz: parselmouth.Sound):
    floor, ceiling = _adaptive_pitch_bounds(sine_200hz)
    assert 60.0 <= floor < 200
    assert 200 < ceiling <= 700.0


def test_adaptive_pitch_short_recording_graceful(short_sine: parselmouth.Sound):
    """Very short audio (0.5s) should still produce a result, either adaptive or fallback."""
    result, _ = extract_pitch(short_sine, adaptive=True)
    assert result.effective_floor_hz is not None
    assert result.effective_ceiling_hz is not None
    # Should still detect ~200 Hz even on short audio
    assert result.median > 0


def test_adaptive_pitch_dual_tone():
    """Dual-tone signal: adaptive extraction should produce a result without error."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 100 * t) + np.sin(2 * np.pi * 250 * t)
    sound = parselmouth.Sound(samples, sampling_frequency=sr)

    result, _ = extract_pitch(sound, adaptive=True)
    assert result.effective_floor_hz is not None
    assert result.effective_ceiling_hz is not None


def test_adaptive_pitch_to_dict_includes_effective_bounds(sine_200hz: parselmouth.Sound):
    result, _ = extract_pitch(sine_200hz, adaptive=True)
    data = result.to_dict()
    assert "effective_floor_hz" in data
    assert "effective_ceiling_hz" in data
    assert isinstance(data["effective_floor_hz"], float)
    assert isinstance(data["effective_ceiling_hz"], float)


def test_adaptive_pitch_deterministic(sine_200hz: parselmouth.Sound):
    """Same input should produce the same adaptive bounds."""
    result1, _ = extract_pitch(sine_200hz, adaptive=True)
    result2, _ = extract_pitch(sine_200hz, adaptive=True)
    assert result1.effective_floor_hz == result2.effective_floor_hz
    assert result1.effective_ceiling_hz == result2.effective_ceiling_hz


# --- Semitone variability tests ---


def test_std_dev_semitones_uses_log_pitch_scale():
    voiced_values = np.array([100.0, 200.0, 400.0])

    std_dev = _std_dev_semitones(voiced_values)

    assert std_dev == pytest.approx(9.797958971132712)


def test_std_dev_semitones_empty_array_returns_zero():
    assert _std_dev_semitones(np.array([])) == 0.0


def test_std_dev_semitones_non_positive_median_returns_zero():
    assert _std_dev_semitones(np.array([0.0])) == 0.0


def test_std_dev_semitones_single_positive_value_returns_zero():
    assert _std_dev_semitones(np.array([220.0])) == 0.0
