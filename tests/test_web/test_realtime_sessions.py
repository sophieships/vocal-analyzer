"""Tests for realtime WebSocket session lifecycle and backpressure."""

from __future__ import annotations

import time
import wave
from pathlib import Path
from threading import Event, Thread

import numpy as np
import pytest

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.web.realtime_sessions import (
    ActiveRealtimeSessionLimitError,
    RealtimeSession,
    RealtimeSessionDurationExceededError,
    RealtimeSessionManager,
    decode_float32_pcm,
    decode_pcm_frame,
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


def _wait_for(predicate, *, timeout_s: float = 1.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    assert predicate()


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


def test_realtime_session_close_releases_manager_slot_before_worker_join() -> None:
    started = Event()
    release = Event()

    def analyzer_factory(config: RealtimeConfig) -> _BlockingAnalyzer:
        return _BlockingAnalyzer(config, started=started, release=release)

    def session_factory(config: RealtimeConfig, **kwargs) -> RealtimeSession:
        return RealtimeSession(config, analyzer_factory=analyzer_factory, **kwargs)

    manager = RealtimeSessionManager(
        max_active_sessions=1,
        session_factory=session_factory,
    )
    session = manager.create_session(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))
    )
    close_thread = Thread(
        target=lambda: session.close(discard=True, timeout_s=1.0),
        daemon=True,
    )
    replacement: RealtimeSession | None = None
    try:
        session.enqueue_pcm(_pcm_frame())
        assert started.wait(timeout=1.0)
        close_thread.start()

        _wait_for(lambda: manager.active_count == 0, timeout_s=0.5)
        replacement = manager.create_session(
            RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))
        )
    finally:
        release.set()
        close_thread.join(timeout=2.0)
        session.close()
        if replacement is not None:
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


def test_decode_pcm_frame_returns_interleaved_and_mono() -> None:
    stereo = np.array([1.0, -1.0, 0.25, 0.75], dtype="<f4")
    interleaved, mono = decode_pcm_frame(stereo.tobytes(), channel_count=2)
    assert interleaved.tolist() == [1.0, -1.0, 0.25, 0.75]
    assert mono.tolist() == [0.0, 0.5]

    flat = np.array([0.1, -0.2, 0.3], dtype="<f4")
    interleaved_mono, mono_only = decode_pcm_frame(flat.tobytes(), channel_count=1)
    assert interleaved_mono.tolist() == pytest.approx([0.1, -0.2, 0.3])
    assert mono_only.tolist() == pytest.approx([0.1, -0.2, 0.3])
    # The mono downmix for single-channel input is a zero-copy read-only view of
    # the source frame; the recorder and analyzer must tolerate that read-only
    # array since they share it on the WebSocket hot path.
    assert not mono_only.flags.writeable

    with pytest.raises(ValueError, match="finite"):
        decode_pcm_frame(np.array([np.nan], dtype="<f4").tobytes(), channel_count=1)
    with pytest.raises(ValueError, match="align to channel_count"):
        decode_pcm_frame(np.array([1.0, 2.0, 3.0], dtype="<f4").tobytes(), channel_count=2)


def test_decode_pcm_frame_interleaved_feeds_stereo_recorder(tmp_path: Path) -> None:
    stereo = np.zeros(1600 * 2, dtype="<f4")
    stereo[0::2] = 0.5  # left channel
    stereo[1::2] = -0.5  # right channel
    interleaved, _mono = decode_pcm_frame(stereo.tobytes(), channel_count=2)

    recorder = PcmRecorder(
        sample_rate_hz=16_000,
        channel_count=2,
        temp_dir=tmp_path,
        min_duration_s=0.05,
    )
    recorder.append_samples(interleaved)
    wav_path = recorder.finalize_wav(tmp_path / "stereo.wav")

    with wave.open(str(wav_path)) as wav:
        assert wav.getnchannels() == 2
        assert wav.getnframes() == 1600
        first_frame = np.frombuffer(wav.readframes(1), dtype="<i2")
    assert first_frame[0] > 16_000  # left ~ +0.5
    assert first_frame[1] < -16_000  # right ~ -0.5


def test_enqueue_samples_enforces_mono_and_duration_cap() -> None:
    session = RealtimeSession(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",)),
        max_duration_s=0.05,
    )
    try:
        # enqueue_samples must accept a read-only frombuffer view (the decoded
        # hot-path input), not just writable arrays.
        read_only = np.frombuffer(np.zeros(400, dtype=np.float32).tobytes(), dtype="<f4")
        assert not read_only.flags.writeable
        stats = session.enqueue_samples(read_only)
        assert stats.received_samples == 400
        with pytest.raises(ValueError, match="mono 1-D"):
            session.enqueue_samples(np.zeros((10, 2), dtype=np.float32))
        with pytest.raises(RealtimeSessionDurationExceededError):
            session.enqueue_samples(np.zeros(800, dtype=np.float32))
    finally:
        session.close()
