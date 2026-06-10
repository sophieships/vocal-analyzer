"""Tests for the realtime StreamingAnalyzer orchestrator."""

from __future__ import annotations

from copy import deepcopy

import numpy as np
import pytest

from tests.helpers.streaming_audio import awkward_chunks, sine_wave, timestamped_chunks
from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.pitch import PitchEstimate


def _exercise():
    return build_exercise_library(
        ExerciseTargetProfile(
            pitch_anchor_hz=180.0,
            pitch_low_hz=150.0,
            pitch_high_hz=220.0,
            resonance_anchor_hz=1120.0,
            history_count=2,
        )
    )[0]


def _normalized_packets(packets):
    data = [deepcopy(packet.to_dict()) for packet in packets]
    for packet in data:
        packet["status"]["analysis_latency_ms"] = 0.0
    return data


def test_streaming_analyzer_emits_deterministic_packets_for_input_stream() -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.100)
    chunks = timestamped_chunks(
        fixture.samples,
        fixture.sample_rate_hz,
        awkward_chunks(fixture.samples, fixture.sample_rate_hz),
    )
    config = RealtimeConfig(
        sample_rate_hz=fixture.sample_rate_hz,
        enabled_metrics=("levels", "pitch", "rolling_pitch"),
    )

    first = StreamingAnalyzer(config)
    second = StreamingAnalyzer(config)
    first_packets = []
    second_packets = []
    for chunk in chunks:
        first_packets.extend(
            first.accept_samples(
                chunk.samples,
                sample_rate_hz=fixture.sample_rate_hz,
                timestamp_s=chunk.timestamp_s,
            )
        )
        second_packets.extend(
            second.accept_samples(
                chunk.samples,
                sample_rate_hz=fixture.sample_rate_hz,
                timestamp_s=chunk.timestamp_s,
            )
        )

    assert _normalized_packets(first_packets) == _normalized_packets(second_packets)
    assert [packet.packet_index for packet in first_packets] == list(range(5))
    assert first_packets[-1].frame.voiced is True
    assert first_packets[-1].frame.f0_hz == pytest.approx(180.0, abs=2.0)
    assert first_packets[-1].rolling is not None


def test_streaming_analyzer_level_gates_quiet_periodic_room_noise() -> None:
    """A -59 dBFS hum (air filter / fan) must stay unvoiced by default.

    The hum is periodic, so it sails through the autocorrelation confidence
    gate — only the min_level_dbfs gate keeps the practice ring dark while the
    room is "quiet". Lowering the gate (the escape hatch for unusual setups)
    must bring the old behaviour back.
    """
    hum = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=16_000,
        duration_s=0.200,
        amplitude=0.0016,  # RMS ~= -59 dBFS
    )

    gated = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=hum.sample_rate_hz,
            enabled_metrics=("levels", "pitch"),
        )
    )
    permissive = StreamingAnalyzer(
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
        hum.samples, sample_rate_hz=hum.sample_rate_hz, timestamp_s=0.0
    )

    assert gated_packets and permissive_packets
    assert all(packet.frame.voiced is False for packet in gated_packets)
    assert all(packet.frame.f0_hz is None for packet in gated_packets)
    assert any(packet.frame.voiced for packet in permissive_packets)


@pytest.mark.parametrize("sample_rate_hz", [16_000, 48_000])
def test_streaming_analyzer_handles_common_sample_rates(sample_rate_hz: int) -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=sample_rate_hz, duration_s=0.100)
    analyzer = StreamingAnalyzer(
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

    assert len(packets) == 5
    assert packets[-1].timestamp_s == pytest.approx(0.080)
    assert packets[-1].frame.f0_hz == pytest.approx(180.0, abs=2.0)


def test_streaming_analyzer_scores_configured_exercise_frames() -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.100)
    analyzer = StreamingAnalyzer(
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


def test_streaming_analyzer_windows_multi_hop_chunks_by_frame_position(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vocal_analyzer.realtime.analyzer as analyzer_module

    observed_tail_values: list[float] = []

    def estimate_from_window_tail(samples, *, sample_rate_hz: int, **_kwargs):
        assert sample_rate_hz == 16_000
        assert len(samples) > 0
        observed_tail_values.append(float(samples[-1]))
        return PitchEstimate(
            f0_hz=round(float(samples[-1]) * 1000.0, 1),
            confidence=1.0,
            voiced=True,
            window_duration_s=len(samples) / sample_rate_hz,
        )

    monkeypatch.setattr(analyzer_module, "estimate_f0", estimate_from_window_tail)
    analyzer = StreamingAnalyzer(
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

    assert [packet.frame.f0_hz for packet in packets] == [100.0, 200.0, 300.0]
    assert [packet.input.peak for packet in packets] == pytest.approx([0.1, 0.2, 0.3])
    assert packets[-1].rolling is not None
    assert packets[-1].rolling.median_f0_hz == pytest.approx(200.0)
    assert observed_tail_values == pytest.approx([0.1, 0.2, 0.3])


def test_disabled_metrics_skip_heavy_preview_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    import vocal_analyzer.realtime.analyzer as analyzer_module

    def fail(*_args, **_kwargs):
        raise AssertionError("disabled preview module should not run")

    monkeypatch.setattr(analyzer_module, "estimate_f0", fail)
    monkeypatch.setattr(analyzer_module, "sibilant_candidate_from_samples", fail)
    monkeypatch.setattr(analyzer_module, "estimate_live_quality", fail)
    monkeypatch.setattr(analyzer_module, "estimate_live_resonance", fail)

    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.040)
    analyzer = StreamingAnalyzer(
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


def test_streaming_analyzer_rejects_sample_rate_mismatch_and_bad_samples() -> None:
    analyzer = StreamingAnalyzer(RealtimeConfig(sample_rate_hz=16_000))

    with pytest.raises(ValueError, match="sample_rate_hz"):
        analyzer.accept_samples(np.zeros(320), sample_rate_hz=48_000, timestamp_s=0.0)
    with pytest.raises(ValueError, match="mono"):
        analyzer.accept_samples(np.zeros((2, 320)), sample_rate_hz=16_000, timestamp_s=0.0)
    with pytest.raises(ValueError, match="finite"):
        analyzer.accept_samples(np.array([0.0, np.nan]), sample_rate_hz=16_000, timestamp_s=0.0)
