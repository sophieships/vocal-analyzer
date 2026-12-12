"""Tests for the live analyzer the server runs, through the Rust core's binding."""

from __future__ import annotations

import numpy as np
import pytest

from tests.helpers.streaming_audio import (
    deterministic_noise,
    fricative_like_noise,
    harmonic_complex,
    sine_wave,
    vowel_like_harmonic,
)
from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.models.profiles import FEMININE_REFERENCE
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig


def _exercise():
    library = build_exercise_library(
        ExerciseTargetProfile(
            pitch_anchor_hz=180.0,
            pitch_low_hz=150.0,
            pitch_high_hz=220.0,
            history_count=2,
        ),
        FEMININE_REFERENCE,
    )
    return {exercise.id: exercise for exercise in library}["constant-pitch"]


def test_streaming_analyzer_level_gates_quiet_periodic_room_noise() -> None:
    """A -59 dBFS hum (air filter / fan) must stay unvoiced by default.

    The hum is periodic, so it sails through the autocorrelation confidence
    gate — only the level gates keep the practice ring dark while the room is
    "quiet". Lowering min_level_dbfs (the escape hatch for unusual, very quiet
    setups) must still admit a quiet signal, provided it actually rises above
    an even quieter room bed — a constant tone with no quieter background is
    indistinguishable from the room itself and stays gated.
    """
    hum = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=16_000,
        duration_s=0.200,
        amplitude=0.0016,  # RMS ~= -59 dBFS
    )
    room_bed = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=16_000,
        duration_s=0.300,
        amplitude=0.00025,  # RMS ~= -75 dBFS: a room quieter than the hum
    )

    gated = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=hum.sample_rate_hz,
            enabled_metrics=("levels", "pitch"),
        )
    )
    permissive = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=hum.sample_rate_hz,
            min_level_dbfs=-80.0,
            enabled_metrics=("levels", "pitch"),
        )
    )

    gated_packets = gated.accept_samples(
        hum.samples, sample_rate_hz=hum.sample_rate_hz, timestamp_s=0.0
    )
    permissive_packets = permissive.accept_samples(
        np.concatenate([room_bed.samples, hum.samples]),
        sample_rate_hz=hum.sample_rate_hz,
        timestamp_s=0.0,
    )

    assert gated_packets and permissive_packets
    assert all(packet.frame.voiced is False for packet in gated_packets)
    assert all(packet.frame.f0_hz is None for packet in gated_packets)
    # Past the bed→hum boundary (50 ms pitch window), the hum reads voiced.
    hum_packets = [p for p in permissive_packets if p.frame.timestamp_s >= 0.350]
    assert hum_packets
    assert all(packet.frame.voiced for packet in hum_packets)


def test_streaming_analyzer_noise_floor_gates_room_above_absolute_floor() -> None:
    """Steady room noise louder than min_level_dbfs must still stay unvoiced.

    Regression for a real session: a filtered room at ~-46 dBFS cleared the
    -50 dBFS absolute gate and logged 50 s of an ~88 Hz "voice" (and formant
    dispersion rows) while the user wasn't speaking. The adaptive gate pins
    the rolling room floor and demands headroom over it, so the noise can
    never read as voice — while speech (here ~-23 dBFS) still does.
    """
    sample_rate_hz = 16_000
    noise = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=1.0,
        amplitude=0.0071,  # RMS ~= -46 dBFS: above the -50 absolute floor
    )
    speech = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=0.5,
        amplitude=0.1,  # RMS ~= -23 dBFS
    )
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "resonance"),
        )
    )

    packets = analyzer.accept_samples(
        np.concatenate([noise.samples, speech.samples]),
        sample_rate_hz=sample_rate_hz,
        timestamp_s=0.0,
    )

    noise_packets = [p for p in packets if p.timestamp_s < 1.0]
    speech_packets = [p for p in packets if p.frame.timestamp_s >= 1.1]
    assert noise_packets and speech_packets
    assert all(packet.frame.voiced is False for packet in noise_packets)
    assert all(packet.frame.f0_hz is None for packet in noise_packets)
    # The live resonance preview shares the gate: no dispersion rows from noise.
    assert all(
        packet.resonance is None or packet.resonance.formant_dispersion_hz is None
        for packet in noise_packets
    )
    assert all(packet.frame.voiced for packet in speech_packets)


def test_streaming_analyzer_warmup_silence_cannot_anchor_the_noise_floor() -> None:
    """Digital silence before capture settles must not disable the gate.

    WebAudio capture commonly opens with a burst of all-zero frames. If those
    anchored the rolling floor, min(noise) * margin would be ~0, the adaptive
    gate would collapse to the absolute floor for the whole window, and the
    -46 dBFS filtered room would read as an ~88 Hz voice again — the exact
    regression the gate exists to stop. NOISE_FLOOR_MIN_RMS keeps warm-up
    zeros out of the floor history.
    """
    sample_rate_hz = 16_000
    warmup = np.zeros(int(sample_rate_hz * 0.5), dtype=np.float32)
    noise = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=1.0,
        amplitude=0.0071,  # RMS ~= -46 dBFS: above the -50 absolute floor
    )
    speech = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=0.5,
        amplitude=0.1,  # RMS ~= -23 dBFS
    )
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "resonance"),
        )
    )

    packets = analyzer.accept_samples(
        np.concatenate([warmup, noise.samples, speech.samples]),
        sample_rate_hz=sample_rate_hz,
        timestamp_s=0.0,
    )

    noise_packets = [p for p in packets if 0.5 <= p.timestamp_s < 1.5]
    speech_packets = [p for p in packets if p.frame.timestamp_s >= 1.6]
    assert noise_packets and speech_packets
    assert all(packet.frame.voiced is False for packet in noise_packets)
    assert all(packet.frame.f0_hz is None for packet in noise_packets)
    assert all(packet.frame.voiced for packet in speech_packets)


def test_streaming_analyzer_loud_continuous_input_never_gates_itself() -> None:
    """With no quiet frame in the window, the adaptive gate stays capped below
    speech level — sustained loud phonation must not read as its own room."""
    tone = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=1.0,
        amplitude=0.1,
    )
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=tone.sample_rate_hz,
            enabled_metrics=("levels", "pitch"),
        )
    )

    packets = analyzer.accept_samples(
        tone.samples, sample_rate_hz=tone.sample_rate_hz, timestamp_s=0.0
    )

    assert packets
    assert all(packet.frame.voiced for packet in packets[7:])


@pytest.mark.parametrize("sample_rate_hz", [16_000, 48_000])
def test_streaming_analyzer_handles_common_sample_rates(sample_rate_hz: int) -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=sample_rate_hz, duration_s=0.200)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
        )
    )

    packets = analyzer.accept_samples(
        fixture.samples,
        sample_rate_hz=sample_rate_hz,
        timestamp_s=0.0,
    )

    assert len(packets) == 10
    assert all("warming_up" in p.frame.reasons for p in packets[:7])
    assert packets[7].timestamp_s == pytest.approx(0.14)
    assert packets[7].frame.timestamp_s == pytest.approx(0.035)
    assert packets[-1].timestamp_s == pytest.approx(0.180)
    assert packets[-1].frame.f0_hz == pytest.approx(180.0, abs=2.0)


def test_streaming_analyzer_scores_configured_exercise_frames() -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.200)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=fixture.sample_rate_hz,
            enabled_metrics=("levels", "pitch"),
            exercise=_exercise(),
        )
    )

    packets = analyzer.accept_samples(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        timestamp_s=0.0,
    )

    scores = [packet.exercise for packet in packets if packet.exercise is not None]
    assert len(scores) == len(packets)
    assert scores[-1].exercise_id == "constant-pitch"
    assert scores[-1].observed_value == pytest.approx(180.0, abs=2.0)
    assert scores[-1].within_target is True
    assert "target_met" in scores[-1].reasons


def test_streaming_analyzer_windows_multi_hop_chunks_by_frame_position() -> None:
    """One chunk of three hops gives three packets, each measuring its own hop."""
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=16_000,
            packet_duration_s=0.020,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
        )
    )
    samples = np.concatenate(
        (
            np.full(320, 0.1, dtype=np.float32),
            np.full(320, 0.2, dtype=np.float32),
            np.full(320, 0.3, dtype=np.float32),
        )
    )

    packets = analyzer.accept_samples(samples, sample_rate_hz=16_000, timestamp_s=0.0)

    assert [packet.timestamp_s for packet in packets] == pytest.approx([0.0, 0.02, 0.04])
    assert [packet.input.peak for packet in packets] == pytest.approx([0.1, 0.2, 0.3])
    assert [packet.input.sample_count for packet in packets] == [320, 320, 320]


def test_disabled_metrics_leave_their_packet_fields_empty() -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.040)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))
    )

    packets = analyzer.accept_samples(
        fixture.samples,
        sample_rate_hz=16_000,
        timestamp_s=0.0,
    )

    assert packets
    assert packets[0].frame.confidence == "unavailable"
    assert packets[0].frame.reasons == ("final_only",)
    assert packets[0].rolling is None
    assert packets[0].sibilants is None
    assert packets[0].quality is None
    assert packets[0].resonance is None


def test_streaming_pitch_keeps_breathy_voice_near_its_own_context() -> None:
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    tone = sine_wave(frequency_hz=178.0, duration_s=0.160, amplitude=0.12)
    noise = deterministic_noise(duration_s=0.160, amplitude=0.10, seed=99)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )
    analyzer.accept_samples(strong.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(
        np.concatenate([tone.samples + noise.samples, np.zeros(2560)]),
        sample_rate_hz=16_000,
        timestamp_s=0.2,
    )
    breathy = [p.frame.f0_hz for p in packets if 0.220 <= p.frame.timestamp_s < 0.360]
    assert len(breathy) == 7
    assert all(f0 is not None and 150.0 <= f0 <= 200.0 for f0 in breathy), breathy


def test_voiced_frication_is_not_reported_as_sibilant_segments() -> None:
    """Frication over a voiced vowel should not count as a separate /s/."""
    sample_rate_hz = 44_100
    lead = vowel_like_harmonic(
        f0_hz=180.0, sample_rate_hz=sample_rate_hz, duration_s=0.3, amplitude=0.5
    ).samples.astype(np.float64)
    voice = vowel_like_harmonic(
        f0_hz=180.0, sample_rate_hz=sample_rate_hz, duration_s=0.5, amplitude=0.2
    ).samples.astype(np.float64)
    frication = fricative_like_noise(
        sample_rate_hz=sample_rate_hz, duration_s=0.5, amplitude=0.5
    ).samples.astype(np.float64)
    samples = np.concatenate([lead, voice + frication, np.zeros(round(0.16 * sample_rate_hz))])

    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "sibilants"),
        )
    )
    packets = analyzer.accept_samples(samples, sample_rate_hz=sample_rate_hz, timestamp_s=0.0)

    mixed = [p for p in packets if 0.40 <= p.frame.timestamp_s < 0.80]
    assert len(mixed) == 20
    assert all(p.frame.voiced for p in mixed), "mix must stay voiced"
    last = next(p.sibilants for p in reversed(packets) if p.sibilants is not None)
    assert last.segment_count == 0, (last.segment_count, last.total_duration_s)


def test_sibilant_segments_survive_a_vowel_to_fricative_transition() -> None:
    """Allow the last voiced window to clear the fricative onset.
    A short post-vowel fricative therefore yields the same sibilant output
    whether or not the pitch lane is enabled."""
    sample_rate_hz = 44_100
    vowel = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=0.3,
    ).samples
    fricative = fricative_like_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=0.06,
        amplitude=0.4,
    ).samples
    samples = np.concatenate([vowel, fricative, np.zeros(round(0.16 * sample_rate_hz))])

    results = {}
    for label, metrics in (
        ("with_pitch", ("levels", "pitch", "sibilants")),
        ("without_pitch", ("levels", "sibilants")),
    ):
        analyzer = CoreStreamingAnalyzer(
            RealtimeConfig(sample_rate_hz=sample_rate_hz, enabled_metrics=metrics)
        )
        packets = analyzer.accept_samples(samples, sample_rate_hz=sample_rate_hz, timestamp_s=0.0)
        last = next(p.sibilants for p in reversed(packets) if p.sibilants is not None)
        results[label] = last

    assert results["with_pitch"].segment_count == results["without_pitch"].segment_count
    assert results["with_pitch"].segment_count >= 1
    assert results["with_pitch"].total_duration_s == pytest.approx(
        results["without_pitch"].total_duration_s
    )


def test_streaming_analyzer_rejects_sample_rate_mismatch_and_bad_samples() -> None:
    analyzer = CoreStreamingAnalyzer(RealtimeConfig(sample_rate_hz=16_000))

    with pytest.raises(ValueError, match="sample_rate_hz"):
        analyzer.accept_samples(np.zeros(320), sample_rate_hz=48_000, timestamp_s=0.0)
    with pytest.raises(ValueError, match="mono"):
        analyzer.accept_samples(np.zeros((2, 320)), sample_rate_hz=16_000, timestamp_s=0.0)
    with pytest.raises(ValueError, match="finite"):
        analyzer.accept_samples(np.array([0.0, np.nan]), sample_rate_hz=16_000, timestamp_s=0.0)
