"""Tests for the realtime StreamingAnalyzer orchestrator."""

from __future__ import annotations

from copy import deepcopy

import numpy as np
import pytest

from tests.helpers.streaming_audio import awkward_chunks, sine_wave, timestamped_chunks
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig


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
