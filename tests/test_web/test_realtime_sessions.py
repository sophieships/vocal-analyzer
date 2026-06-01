"""Tests for realtime WebSocket session lifecycle and backpressure."""

from __future__ import annotations

from threading import Event, Thread

import numpy as np
import pytest

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.web.realtime_sessions import (
    ActiveRealtimeSessionLimitError,
    RealtimeSession,
    RealtimeSessionManager,
    decode_float32_pcm,
)


class _BlockingAnalyzer:
    def __init__(
        self,
        config: RealtimeConfig,
        *,
        started: Event,
        release: Event,
    ) -> None:
        self._inner = StreamingAnalyzer(config)
        self._started = started
        self._release = release

    def accept_samples(self, *args, **kwargs):
        self._started.set()
        assert self._release.wait(timeout=2.0)
        return self._inner.accept_samples(*args, **kwargs)


def _pcm_frame(*, duration_s: float = 0.040) -> bytes:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=duration_s)
    return fixture.samples.astype("<f4").tobytes()


def test_realtime_session_drops_stale_pcm_when_analyzer_is_slow() -> None:
    started = Event()
    release = Event()

    def factory(config: RealtimeConfig) -> _BlockingAnalyzer:
        return _BlockingAnalyzer(config, started=started, release=release)

    session = RealtimeSession(
        RealtimeConfig(
            sample_rate_hz=16_000,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
        ),
        analyzer_factory=factory,
        max_queue_chunks=1,
    )
    try:
        session.enqueue_pcm(_pcm_frame())
        assert started.wait(timeout=1.0)

        session.enqueue_pcm(_pcm_frame())
        stats = session.enqueue_pcm(_pcm_frame())

        assert stats.queue_depth <= 1
        assert stats.dropped_packets >= 1
        assert stats.dropped_samples >= 640

        release.set()
        assert session.wait_until_idle(timeout_s=2.0)
        packets = session.drain_packets()

        assert packets
        assert any(packet.status.dropped_packets >= 1 for packet in packets)
        assert any("dropped_packets" in packet.status.reasons for packet in packets)
    finally:
        release.set()
        session.close()


def test_realtime_session_close_cleans_queues_and_releases_manager_slot() -> None:
    manager = RealtimeSessionManager(max_active_sessions=1)
    session = manager.create_session(RealtimeConfig(sample_rate_hz=16_000))

    assert manager.active_count == 1
    session.enqueue_pcm(_pcm_frame())
    session.close(discard=True)

    stats = session.stats()
    assert stats.closed is True
    assert stats.queue_depth == 0
    assert manager.active_count == 0

    replacement = manager.create_session(RealtimeConfig(sample_rate_hz=16_000))
    replacement.close()
    assert manager.active_count == 0


def test_realtime_session_graceful_close_does_not_drop_full_queue() -> None:
    started = Event()
    release = Event()
    closed = Event()

    def factory(config: RealtimeConfig) -> _BlockingAnalyzer:
        return _BlockingAnalyzer(config, started=started, release=release)

    session = RealtimeSession(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",)),
        analyzer_factory=factory,
        max_queue_chunks=1,
    )
    try:
        session.enqueue_pcm(_pcm_frame())
        assert started.wait(timeout=1.0)
        session.enqueue_pcm(_pcm_frame())

        close_thread = Thread(
            target=lambda: (session.close(discard=False), closed.set()),
            daemon=True,
        )
        close_thread.start()

        assert session.stats().dropped_packets == 0
        release.set()
        assert closed.wait(timeout=2.0)
        assert session.stats().dropped_packets == 0
    finally:
        release.set()
        session.close()


def test_realtime_session_manager_enforces_active_session_limit() -> None:
    manager = RealtimeSessionManager(max_active_sessions=1)
    session = manager.create_session(RealtimeConfig(sample_rate_hz=16_000))
    try:
        with pytest.raises(ActiveRealtimeSessionLimitError):
            manager.create_session(RealtimeConfig(sample_rate_hz=16_000))
    finally:
        session.close()


def test_decode_float32_pcm_downmixes_stereo_and_rejects_bad_frames() -> None:
    stereo = np.array([1.0, -1.0, 0.25, 0.75], dtype="<f4")

    assert decode_float32_pcm(stereo.tobytes(), channel_count=2).tolist() == [0.0, 0.5]

    with pytest.raises(ValueError, match="finite"):
        decode_float32_pcm(
            np.array([np.nan], dtype="<f4").tobytes(),
            channel_count=1,
        )
    with pytest.raises(ValueError, match="float32"):
        decode_float32_pcm(b"\x00", channel_count=1)
