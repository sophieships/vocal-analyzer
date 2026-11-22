"""Contract tests for engine primitives reused by realtime analysis."""

import numpy as np
import parselmouth
import pytest

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.engine.pitch import extract_pitch_frame_track


def _sound_fixture() -> parselmouth.Sound:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=1.0)
    return parselmouth.Sound(fixture.samples, sampling_frequency=fixture.sample_rate_hz)


def test_pitch_frame_track_supports_20ms_nonadaptive_contract() -> None:
    sound = _sound_fixture()

    track = extract_pitch_frame_track(sound, adaptive=False, time_step=0.020)

    assert track.effective_floor_hz == 75.0
    assert track.effective_ceiling_hz == 600.0
    assert track.frequencies_hz.shape == track.times_s.shape
    assert len(track.frequencies_hz) > 40
    assert track.times_s[0] > 0.0
    assert track.times_s[-1] < sound.get_total_duration()
    np.testing.assert_allclose(np.diff(track.times_s), 0.020, atol=1e-9)
    assert np.median(track.frequencies_hz[track.frequencies_hz > 0]) == pytest.approx(
        180.0,
        abs=1.0,
    )
