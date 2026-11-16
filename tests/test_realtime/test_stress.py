"""Stress and failure-mode tests for realtime session primitives."""

from __future__ import annotations

import pytest

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.web.realtime_sessions import (
    RealtimeSession,
    RealtimeSessionDurationExceededError,
    RealtimeSessionManager,
)


def _pcm_frame(*, sample_rate_hz: int = 16_000, duration_s: float = 0.020) -> bytes:
    fixture = sine_wave(sample_rate_hz=sample_rate_hz, duration_s=duration_s)
    return fixture.samples.astype("<f4").tobytes()


def test_packet_burst_keeps_session_queues_bounded() -> None:
    session = RealtimeSession(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",)),
        max_queue_chunks=2,
        max_output_packets=4,
    )
    try:
        for _ in range(80):
            stats = session.enqueue_pcm(_pcm_frame())
            assert stats.queue_depth <= 2

        assert session.wait_until_idle(timeout_s=2.0)
        packets = session.drain_packets()

        assert len(packets) <= 4
        assert session.stats().queue_depth == 0
    finally:
        session.close()


def test_long_running_session_limit_cleans_up_manager_slot() -> None:
    def factory(config: RealtimeConfig, **kwargs) -> RealtimeSession:
        return RealtimeSession(config, max_duration_s=0.050, **kwargs)

    manager = RealtimeSessionManager(max_active_sessions=1, session_factory=factory)
    session = manager.create_session(RealtimeConfig(sample_rate_hz=16_000))
    try:
        with pytest.raises(RealtimeSessionDurationExceededError):
            session.enqueue_pcm(_pcm_frame(duration_s=0.080))
    finally:
        session.close()

    assert manager.active_count == 0
    replacement = manager.create_session(RealtimeConfig(sample_rate_hz=16_000))
    replacement.close()


def test_streaming_analyzer_rejects_sample_rate_mismatch_under_load() -> None:
    analyzer = CoreStreamingAnalyzer(RealtimeConfig(sample_rate_hz=16_000))
    fixture = sine_wave(sample_rate_hz=48_000, duration_s=0.080)

    with pytest.raises(ValueError, match="sample_rate_hz"):
        analyzer.accept_samples(
            fixture.samples,
            sample_rate_hz=fixture.sample_rate_hz,
            timestamp_s=0.0,
        )
