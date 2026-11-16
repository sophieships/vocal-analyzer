"""The server's live analyzer, the Rust core through its binding, as a session sees it."""

from __future__ import annotations

import pytest

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimePacket


def test_a_steady_tone_reads_as_voiced_at_its_pitch_packet_by_packet() -> None:
    config = RealtimeConfig(sample_rate_hz=16_000, packet_duration_s=0.02)
    analyzer = CoreStreamingAnalyzer(config)
    tone = sine_wave(frequency_hz=220.0, sample_rate_hz=16_000, duration_s=1.0).samples

    packets = analyzer.accept_samples(tone[:8_000], sample_rate_hz=16_000, timestamp_s=0.0)
    packets += analyzer.accept_samples(tone[8_000:], sample_rate_hz=16_000, timestamp_s=0.5)

    assert all(isinstance(packet, RealtimePacket) for packet in packets)
    # One packet per 20 ms hop across the second, numbered and timed without gaps.
    assert [packet.packet_index for packet in packets] == list(range(50))
    assert packets[1].timestamp_s - packets[0].timestamp_s == pytest.approx(0.02)
    settled = packets[-10:]
    assert all(packet.frame.voiced for packet in settled)
    assert all(packet.frame.f0_hz == pytest.approx(220.0, abs=2.0) for packet in settled)


def test_a_chunk_at_another_sample_rate_is_refused() -> None:
    analyzer = CoreStreamingAnalyzer(RealtimeConfig(sample_rate_hz=16_000))
    tone = sine_wave(sample_rate_hz=48_000, duration_s=0.1).samples

    with pytest.raises(ValueError, match="sample_rate_hz must match"):
        analyzer.accept_samples(tone, sample_rate_hz=48_000, timestamp_s=0.0)
