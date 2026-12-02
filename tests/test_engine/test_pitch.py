"""Tests for pitch extraction."""

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.pitch import (
    PitchFrameTrack,
    _std_dev_semitones,
    extract_pitch,
    extract_pitch_frame_track,
    summarize_pitch_frame_track,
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
    assert result.range == 0.0
    assert result.percentage_voiced == 0.0
    assert result.std_dev_semitones is None
    assert result.p5_hz is None
    assert result.p25_hz is None
    assert result.p75_hz is None
    assert result.p95_hz is None
    assert result.iqr_hz is None
    assert result.pitch_dynamism_quotient is None
    assert len(voiced_info.voiced_times) == 0


@pytest.mark.parametrize(
    ("frames", "expected_range"),
    [
        # P5 is 100.3 Hz and P95 is 109.3 Hz after interpolating the three voiced frames.
        ([0, 110, 100, 0, 103], 9.0),
        ([0, 125, 0], 0.0),
    ],
)
def test_pitch_range_interpolates_only_voiced_frames(frames, expected_range):
    track = PitchFrameTrack(np.array(frames), np.arange(len(frames)) * 0.01, 75.0, 600.0)
    result, _ = summarize_pitch_frame_track(track)
    assert result.range == expected_range


def test_pitch_range_excludes_a_single_octave_jump():
    frames = np.array([180.0] * 10 + [400.0] + [200.0] * 10)
    track = PitchFrameTrack(frames, np.arange(len(frames)) * 0.01, 75.0, 600.0)
    result, _ = summarize_pitch_frame_track(track)

    assert (result.min, result.max, result.range) == (180.0, 400.0, 20.0)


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


def test_frame_track_times_match_per_frame_praat_calls(sine_200hz: parselmouth.Sound):
    """pitch.xs() must equal the old per-frame get_time_from_frame_number loop."""
    track = extract_pitch_frame_track(sine_200hz, adaptive=False)

    pitch = sine_200hz.to_pitch_ac(
        pitch_floor=track.effective_floor_hz,
        pitch_ceiling=track.effective_ceiling_hz,
        very_accurate=True,
    )
    expected = np.array([pitch.get_time_from_frame_number(i + 1) for i in range(pitch.n_frames)])

    assert track.times_s.shape == expected.shape
    np.testing.assert_allclose(track.times_s, expected)


# --- Adaptive pitch extraction tests ---


def test_adaptive_pitch_silence_falls_back_to_defaults(silence: parselmouth.Sound):
    result, _ = extract_pitch(silence, adaptive=True)
    assert result.effective_floor_hz == 75.0
    assert result.effective_ceiling_hz == 600.0


def test_explicit_bounds_skip_adaptive(sine_200hz: parselmouth.Sound):
    result, _ = extract_pitch(sine_200hz, pitch_floor=100.0, pitch_ceiling=400.0, adaptive=True)
    # Explicit overrides should be used directly, not the adaptive ones
    assert result.effective_floor_hz == 100.0
    assert result.effective_ceiling_hz == 400.0


# --- Semitone variability tests ---


def test_std_dev_semitones_uses_log_pitch_scale():
    voiced_values = np.array([100.0, 200.0, 400.0])

    std_dev = _std_dev_semitones(voiced_values)

    assert std_dev == pytest.approx(9.797958971132712)
