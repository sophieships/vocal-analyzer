"""Tests for CPPS computed over cepstrogram chunks on Praat's frame grid."""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest
from parselmouth import praat

from vocal_analyzer.engine import voice_quality
from vocal_analyzer.engine.voice_quality import extract_cpps


def _voiced_signal(sample_rate: int, n_samples: int, seed: int = 0) -> parselmouth.Sound:
    """A gliding harmonic voice that stops and starts, over low noise."""
    rng = np.random.default_rng(seed)
    t = np.arange(n_samples) / sample_rate
    f0 = 180 + 40 * np.sin(2 * np.pi * 0.3 * t)
    phase = 2 * np.pi * np.cumsum(f0) / sample_rate
    voice = sum(np.sin(k * phase) / k for k in range(1, 12))
    gate = np.sin(2 * np.pi * 0.5 * t) > 0
    return parselmouth.Sound(
        0.2 * voice * gate + rng.normal(0, 0.01, n_samples), sampling_frequency=sample_rate
    )


def _resample_count_is_odd(sample_rate: int, n_samples: int) -> bool:
    sound = parselmouth.Sound(np.zeros(n_samples), sampling_frequency=sample_rate)
    return sound.resample(10_000, 50).n_samples % 2 == 1


def _samples_near(sample_rate: int, seconds: float, *, odd_resample: bool) -> int:
    """The first sample count from ``seconds`` whose 10 kHz resample has the given parity."""
    n_samples = round(sample_rate * seconds)
    while _resample_count_is_odd(sample_rate, n_samples) != odd_resample:
        n_samples += 1
    return n_samples


def _praat_cepstrogram(sound: parselmouth.Sound) -> parselmouth.Data:
    return praat.call(sound, "To PowerCepstrogram", 60.0, 0.002, 5000.0, 50.0)


def _praat_frame_values(sound: parselmouth.Sound) -> np.ndarray:
    return voice_quality._cpps_frame_values(_praat_cepstrogram(sound))


def _praat_get_cpps(sound: parselmouth.Sound) -> float:
    return praat.call(
        _praat_cepstrogram(sound),
        "Get CPPS",
        True,
        0.01,
        0.001,
        60.0,
        330.0,
        0.05,
        "Parabolic",
        0.001,
        0.0,
        "Exponential decay",
        "Robust",
    )


def _chunked_frame_values(sound: parselmouth.Sound, chunk_frames: int = 300) -> np.ndarray:
    """Chunks of 300 frames (0.6 s) by default, so a few seconds of audio crosses several seams."""
    frame_count, first_time = voice_quality._cpps_frame_grid(sound)
    return voice_quality._chunked_cpps_frame_values(sound, frame_count, first_time, chunk_frames)


@pytest.fixture
def small_cpps_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice_quality, "_CPPS_CHUNK_FRAMES", 300)


def test_cpps_frame_values_average_to_praats_get_cpps() -> None:
    sound = _voiced_signal(16_000, 32_000)

    frame_values = _praat_frame_values(sound)

    assert frame_values.mean() == pytest.approx(_praat_get_cpps(sound), abs=1e-12)


@pytest.mark.parametrize("sample_rate", [10_000, 16_000, 22_050, 44_100, 48_000])
@pytest.mark.parametrize(
    "seconds",
    [0.05, 0.1, 0.1019, 0.102, 1.0, 3.1, 3.10005, 7.4321],
)
def test_cpps_frame_grid_matches_praats_cepstrogram(sample_rate: int, seconds: float) -> None:
    samples = np.zeros(round(sample_rate * seconds))
    sound = parselmouth.Sound(samples, sampling_frequency=sample_rate)
    cepstrogram = _praat_cepstrogram(sound)

    frame_count, first_time = voice_quality._cpps_frame_grid(sound)

    assert frame_count == praat.call(cepstrogram, "Get number of frames")
    assert first_time == praat.call(cepstrogram, "Get time from frame number", 1)


@pytest.mark.parametrize("sample_rate", [16_000, 44_100, 48_000])
@pytest.mark.parametrize("seconds", [2.5, 3.7])
def test_chunked_cpps_matches_whole_recording_frames(sample_rate: int, seconds: float) -> None:
    """Without rounding ties, chunk seams leave every frame as Praat computes it."""
    sound = _voiced_signal(sample_rate, _samples_near(sample_rate, seconds, odd_resample=True))

    chunked = _chunked_frame_values(sound)
    whole = _praat_frame_values(sound)

    assert chunked.shape == whole.shape
    assert np.abs(chunked - whole).max() < 1e-9


def test_chunked_cpps_analyses_at_most_one_chunk_and_its_margins_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = _voiced_signal(16_000, _samples_near(16_000, 5.0, odd_resample=True))
    call = voice_quality.praat.call
    analyzed: list[int] = []

    def counting_call(*args: object) -> object:
        result = call(*args)
        if args[1] == "To PowerCepstrogram":
            analyzed.append(int(call(result, "Get number of frames")))
        return result

    monkeypatch.setattr(voice_quality.praat, "call", counting_call)
    _chunked_frame_values(sound)

    assert len(analyzed) == 9
    assert max(analyzed) == 300 + 2 * 25


@pytest.mark.parametrize("sample_rate", [16_000, 48_000])
def test_chunked_cpps_resolves_window_ties_the_same_way_in_every_chunk(sample_rate: int) -> None:
    sound = _voiced_signal(sample_rate, _samples_near(sample_rate, 3.3, odd_resample=False))

    one_chunk = _chunked_frame_values(sound, chunk_frames=5000)
    many_chunks = _chunked_frame_values(sound)

    assert np.abs(many_chunks - one_chunk).max() < 1e-9


@pytest.mark.parametrize("sample_rate", [16_000, 48_000])
def test_chunked_cpps_mean_stays_within_parity_of_praat_on_window_ties(sample_rate: int) -> None:
    """On tied windows Praat's own choice varies per frame; the mean stays within 0.005 dB."""
    sound = _voiced_signal(sample_rate, _samples_near(sample_rate, 3.3, odd_resample=False))

    chunked = _chunked_frame_values(sound)
    whole = _praat_frame_values(sound)

    assert chunked.shape == whole.shape
    assert abs(chunked.mean() - whole.mean()) <= 0.005


def test_extract_cpps_over_chunks_reports_praats_value(small_cpps_chunks: None) -> None:
    sound = _voiced_signal(16_000, _samples_near(16_000, 3.0, odd_resample=True))

    assert extract_cpps(sound) == round(_praat_get_cpps(sound), 2)


def test_extract_cpps_over_chunks_returns_none_for_silence(small_cpps_chunks: None) -> None:
    sound = parselmouth.Sound(np.zeros(16_000 * 3), sampling_frequency=16_000)

    assert extract_cpps(sound) is None


def test_extract_cpps_reports_praats_value_for_audio_shorter_than_the_window() -> None:
    sound = _voiced_signal(16_000, 800)

    assert extract_cpps(sound) == round(_praat_get_cpps(sound), 2)


@pytest.mark.parametrize(
    ("n_samples", "window_ties"),
    [
        # 10 kHz, so the resample is the sound itself. One frame centered on the
        # recording: a 1,000-sample recording's 100 ms window starts at its
        # first sample's left edge, half a sample before that sample's center.
        (1000, True),
        (1001, False),
        # Praat shortens the window to a 50.1 ms recording, whose one window
        # also starts at the left edge.
        (501, True),
        (33_000, True),
        (33_001, False),
    ],
)
def test_cpps_first_window_reports_ties_where_the_window_starts_between_samples(
    n_samples: int, window_ties: bool
) -> None:
    sound = parselmouth.Sound(np.zeros(n_samples), sampling_frequency=10_000)
    resampled = sound.resample(10_000, 50)
    _, first_time = voice_quality._cpps_frame_grid(sound)

    assert voice_quality._cpps_first_window(sound, resampled, first_time)[1] is window_ties


def test_chunked_cpps_takes_the_later_sample_on_window_ties() -> None:
    """At 10 kHz a tie recording with one more sample at the end moves every window
    half a sample later, onto the later sample; one more at the start moves them
    onto the earlier one. Praat analyses both without ties."""
    sound = _voiced_signal(10_000, 33_000)
    samples = sound.values[0]
    later = _praat_frame_values(parselmouth.Sound(np.append(samples, 0.0), 10_000))
    earlier = _praat_frame_values(parselmouth.Sound(np.insert(samples, 0, 0.0), 10_000))
    assert np.abs(later - earlier).max() > 0.1

    chunked = _chunked_frame_values(sound)

    assert np.abs(chunked - later).max() < 1e-9


def test_chunked_cpps_refuses_a_recording_shorter_than_the_window() -> None:
    sound = _voiced_signal(16_000, 800)
    frame_count, first_time = voice_quality._cpps_frame_grid(sound)

    with pytest.raises(ValueError, match="window"):
        voice_quality._chunked_cpps_frame_values(sound, frame_count, first_time, 300)
