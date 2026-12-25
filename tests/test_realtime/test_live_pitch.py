"""Pitch decisions on the live capture clock."""

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers.streaming_audio import (
    deterministic_noise,
    harmonic_complex,
    sine_wave,
    vowel_like_harmonic,
)
from tests.test_realtime.test_analyzer import _exercise
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig


def _analyze(samples):
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=16000,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
            exercise=_exercise(),
        )
    )
    return analyzer.accept_samples(samples, sample_rate_hz=16000, timestamp_s=0.0)


def _tone(amplitudes, duration=0.2):
    return harmonic_complex(frequency_hz=170, amplitudes=amplitudes, duration_s=duration).samples


def test_each_packet_uses_the_latest_finalized_center_for_pitch_and_score():
    t = np.arange(48000) / 16000
    samples = (0.5 * np.sin(2 * np.pi * (150 * t + 20 * t**2))).astype(np.float32)
    packets = _analyze(samples)
    smoother = vocal_analyzer_core.FixedLagPitchSmoother(
        16000, pitch_floor_hz=75, pitch_ceiling_hz=600
    )
    frames = smoother.push_samples(samples)
    assert len(packets) == 150
    assert len(frames) == 286
    for packet, point in zip(packets[7:], frames[1::2], strict=True):
        assert packet.frame.timestamp_s == pytest.approx(point["time_s"])
        assert packet.frame.f0_hz == round(point["f0_hz"], 2)
        assert packet.exercise.timestamp_s == packet.frame.timestamp_s
        assert packet.exercise.observed_value == packet.frame.f0_hz


def test_dominant_second_harmonic_is_ambiguous_and_excluded_from_scoring():
    samples = np.concatenate([_tone((0.8, 0.15)), _tone((0.05, 0.8), 0.4), np.zeros(6400)])
    packets = _analyze(samples)
    conflict = [p for p in packets if 0.25 <= p.frame.timestamp_s <= 0.55]
    assert conflict
    for packet in conflict:
        assert packet.frame.voiced
        assert packet.frame.f0_hz == pytest.approx(170, abs=2)
        assert "pitch_ambiguous" in packet.frame.reasons
        assert packet.exercise.observed_value is None
        assert "pitch_ambiguous" in packet.exercise.reasons
        assert packet.rolling.percentage_voiced == 1
    assert all("pitch_ambiguous" not in p.frame.reasons for p in packets if not p.frame.voiced)


def test_repeated_transient_dominant_harmonics_keep_the_fundamental():
    voice = _tone((0.8, 0.15))
    flipped = _tone((0.05, 0.8), 0.080)
    packets = _analyze(np.concatenate([voice, flipped, voice, flipped, voice]))
    voiced = [p.frame.f0_hz for p in packets if p.frame.voiced]
    assert len(voiced) >= 25
    assert all(f0 == pytest.approx(170, abs=6) for f0 in voiced)
    assert "pitch_ambiguous" not in packets[-1].frame.reasons


def test_off_context_weak_tone_in_noise_does_not_spike():
    noise = deterministic_noise(sample_rate_hz=16000, duration_s=0.4, amplitude=0.10, seed=99)
    weak = sine_wave(frequency_hz=430, sample_rate_hz=16000, duration_s=0.4, amplitude=0.12)
    packets = _analyze(np.concatenate([_tone((0.8, 0.15)), noise.samples + weak.samples]))
    assert any(p.frame.voiced for p in packets)
    assert all(p.frame.f0_hz <= 240 for p in packets if p.frame.voiced)
    assert not packets[-1].frame.voiced


@pytest.mark.parametrize("seed", [0, 616])
def test_noisy_genuine_octave_jump_never_scores_an_old_octave(seed: int) -> None:
    """Broadband energy may imitate a weak lower fundamental, but any
    continuity-held old-octave reading must remain explicitly unscoreable."""
    before = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.200)
    upper = sine_wave(
        frequency_hz=340.0,
        sample_rate_hz=16_000,
        duration_s=0.400,
        amplitude=0.5,
    )
    noise = np.random.default_rng(seed).normal(0.0, 0.03, len(upper.samples))
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=16_000,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
            exercise=_exercise(),
        )
    )

    analyzer.accept_samples(before.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(
        upper.samples + noise,
        sample_rate_hz=16_000,
        timestamp_s=before.duration_s,
    )

    old_octave = [
        packet
        for packet in packets
        if packet.frame.timestamp_s >= 0.300
        and packet.frame.f0_hz is not None
        and packet.frame.f0_hz < 250.0
    ]
    assert all(
        "pitch_ambiguous" in packet.frame.reasons
        and packet.exercise is not None
        and packet.exercise.observed_value is None
        and "pitch_ambiguous" in packet.exercise.reasons
        for packet in old_octave
    )
    assert packets[-1].frame.f0_hz == pytest.approx(340.0, abs=8.0)


def test_streaming_pitch_follows_a_smooth_octave_glide_without_lower_bias() -> None:
    sample_rate_hz = 16_000
    duration_s = 0.800
    times = np.arange(round(sample_rate_hz * duration_s)) / sample_rate_hz
    frequencies = 144.0 + (288.0 - 144.0) * times / duration_s
    phase = 2.0 * np.pi * np.cumsum(frequencies) / sample_rate_hz
    samples = 0.5 * np.sin(phase)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=sample_rate_hz, enabled_metrics=("levels", "pitch"))
    )

    packets = analyzer.accept_samples(samples, sample_rate_hz=sample_rate_hz, timestamp_s=0.0)

    assert not any("pitch_ambiguous" in packet.frame.reasons for packet in packets)
    final_f0 = packets[-1].frame.f0_hz
    assert final_f0 == pytest.approx(265.5, abs=8.0)


def test_split_packet_and_capture_gap_keep_the_original_pitch_clock():
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16000, enabled_metrics=("levels", "pitch", "rolling_pitch"))
    )
    samples = sine_wave(frequency_hz=200, sample_rate_hz=16000, duration_s=0.32).samples
    analyzer.accept_samples(samples[:2560], sample_rate_hz=16000, timestamp_s=1.0)
    [split] = analyzer.accept_samples(samples[2560:2561], sample_rate_hz=16000, timestamp_s=5.0)
    assert split.frame.timestamp_s == pytest.approx(1.035)
    assert split.frame.voiced
    packets = analyzer.accept_samples(
        samples[2561:], sample_rate_hz=16000, timestamp_s=5.0 + 1 / 16000
    )
    assert packets[4].frame.timestamp_s == pytest.approx(1.155)
    assert packets[5].frame.timestamp_s == pytest.approx(5.015)
    assert packets[5].rolling.median_f0_hz is None
    assert packets[6].rolling.median_f0_hz == pytest.approx(200, abs=1)


@pytest.mark.parametrize("f0_hz", [110.0, 196.0, 247.0, 330.0])
def test_a_nearby_fan_does_not_pull_the_voice_down_an_octave(f0_hz: float) -> None:
    """A fan 8 dB below a steady vowel leaves the vowel's own pitch on screen.

    The fan's low noise fills the gaps between the vowel's harmonics. Read as odd harmonics,
    that noise made half or a third of the pitch look real, often for the whole vowel.
    """
    rate, seconds = 16_000, 2.0
    voice = vowel_like_harmonic(f0_hz=f0_hz, duration_s=seconds, amplitude=0.4).samples
    white = np.fft.rfft(deterministic_noise(duration_s=seconds, amplitude=1.0, seed=3).samples)
    falloff = (np.maximum(np.fft.rfftfreq(len(voice), 1 / rate), 80.0) / 80.0) ** -0.83
    hiss = np.fft.irfft(white * falloff, len(voice))
    t = np.arange(len(voice)) / rate
    fan = hiss / hiss.std() + 0.5 * np.sin(2 * np.pi * 118.0 * t)
    fan *= voice.std() / fan.std() * 10 ** (-8 / 20)

    packets = _analyze((voice + fan).astype(np.float32))

    shown = [p.frame.f0_hz for p in packets if p.frame.timestamp_s > 0.2 and p.frame.voiced]
    assert len(shown) > 75
    assert [hz for hz in shown if abs(hz - f0_hz) > 0.05 * f0_hz] == []
