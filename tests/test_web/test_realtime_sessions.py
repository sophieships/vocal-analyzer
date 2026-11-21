"""Tests for realtime WebSocket session lifecycle and backpressure."""

from __future__ import annotations

import threading
import time
import wave
from pathlib import Path
from threading import Event, Thread

import numpy as np
import pytest

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimePacket
from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.realtime.transport import decode_float32_pcm, decode_pcm_frame
from vocal_analyzer.web.realtime_sessions import (
    ActiveRealtimeSessionLimitError,
    RealtimeSession,
    RealtimeSessionDurationExceededError,
    RealtimeSessionManager,
)


class _BlockingAnalyzer:
    def __init__(
        self,
        config: RealtimeConfig,
        *,
        started: Event,
        release: Event,
    ) -> None:
        self._inner = CoreStreamingAnalyzer(config)
        self._started = started
        self._release = release

    def accept_samples(self, *args, **kwargs):
        self._started.set()
        assert self._release.wait(timeout=2.0)
        return self._inner.accept_samples(*args, **kwargs)


def _mono_samples(*, duration_s: float = 0.040) -> np.ndarray:
    return sine_wave(sample_rate_hz=16_000, duration_s=duration_s).samples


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
        session.enqueue_samples(_mono_samples())
        assert started.wait(timeout=1.0)

        session.enqueue_samples(_mono_samples())
        stats = session.enqueue_samples(_mono_samples())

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
    session.enqueue_samples(_mono_samples())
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
        session.enqueue_samples(_mono_samples())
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
        session.enqueue_samples(_mono_samples())
        assert started.wait(timeout=1.0)
        session.enqueue_samples(_mono_samples())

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


def _one_packet_template() -> RealtimePacket:
    """A real RealtimePacket captured from the live analyzer, reused as a stand-in.

    ``_packet_with_status`` rebuilds the outgoing packet from this template's
    fields, so emitting the same frozen object every frame is safe.
    """
    cfg = RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))
    packets = CoreStreamingAnalyzer(cfg).accept_samples(
        sine_wave(sample_rate_hz=16_000, duration_s=0.5).samples.astype(np.float32),
        sample_rate_hz=16_000,
        timestamp_s=0.0,
    )
    assert packets
    return packets[0]


class _OnePacketPerChunkAnalyzer:
    """Emits exactly one packet per consumed chunk so both drop paths race.

    With one output packet per input chunk, the worker's output-queue eviction
    (``_put_output_packet``) runs on the *worker* thread at the same time the
    producer's input-queue eviction (``_put_input_chunk_unlocked``) runs on the
    *producer* thread — two threads mutating ``_dropped_packets`` concurrently.
    That is the exact race the single locking rule must keep exact. ``calls``
    (consumed chunks) is tracked under its own lock for safe reading.
    """

    def __init__(self, _config: RealtimeConfig, template: RealtimePacket) -> None:
        self._lock = threading.Lock()
        self._template = template
        self.calls = 0

    def accept_samples(self, *_args, **_kwargs) -> list[RealtimePacket]:
        with self._lock:
            self.calls += 1
        return [self._template]


def test_realtime_session_queue_eviction_under_contention_conserves_counts() -> None:
    """Under two-thread drop contention, every packet is accounted for exactly once.

    A producer thread hammers the input path far faster than the worker drains
    it (forcing input-queue evictions on the producer thread), while the worker
    emits one packet per consumed chunk into a small output queue that nothing
    drains during the run (forcing output-queue evictions on the worker thread).
    Both threads therefore mutate ``_dropped_packets`` concurrently — the exact
    race the single locking rule guards.

    Because each consumed chunk yields exactly one output packet, the totals
    conserve across both drop paths at quiesce::

        dropped_packets + delivered == submitted

    where ``delivered`` is the output packets still queued at the end. A lock-free
    increment racing the worker would make this drift (see ``RealtimeSession``'s
    docstring). Deterministic: bounded thread join and bounded close timeout, no
    sleeps used as synchronization.
    """
    template = _one_packet_template()
    analyzer = _OnePacketPerChunkAnalyzer(RealtimeConfig(sample_rate_hz=16_000), template)

    session = RealtimeSession(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",)),
        analyzer_factory=lambda _config: analyzer,
        max_queue_chunks=2,  # tiny input queue: the producer overflows it
        max_output_packets=2,  # tiny output queue: the worker overflows it too
    )

    submitted = 2_000
    frame = sine_wave(sample_rate_hz=16_000, duration_s=0.040).samples.astype(np.float32)
    errors: list[BaseException] = []

    def produce() -> None:
        try:
            for _ in range(submitted):
                session.enqueue_samples(frame)
        except BaseException as exc:  # pragma: no cover - surfaced via errors
            errors.append(exc)

    producer = Thread(target=produce, name="contention-producer", daemon=True)
    try:
        producer.start()
        # Bounded join: the producer only enqueues (it evicts rather than blocks),
        # so this returns well within the timeout.
        producer.join(timeout=10.0)
        assert not producer.is_alive(), "producer did not finish enqueuing"
        assert not errors, f"producer raised: {errors!r}"

        # Graceful close drains every still-queued chunk through the worker
        # before the sentinel, then joins the worker — the deterministic quiesce
        # point. discard=False so remaining chunks are consumed, not cleared.
        session.close(discard=False, timeout_s=10.0)

        # The worker captures any exception into ``error`` and dies. If a drop
        # path ever mutates the counters off-lock, ``_record_drops`` raises
        # AssertionError on the worker thread and lands here — so this directly
        # pins the locking rule, not just the count arithmetic.
        assert session.error is None, f"worker raised: {session.error!r}"

        # Delivered = output packets still queued (we never drained during the run).
        delivered = len(session.drain_packets())
        stats = session.stats()

        # The conservation invariant across BOTH drop paths: every submitted
        # chunk became exactly one packet that was either delivered or dropped
        # (as a stale input chunk or an evicted output packet) — never lost,
        # never double-counted.
        assert stats.dropped_packets + delivered == submitted
        # Both racing drop paths actually fired: the producer outruns the worker
        # (input evictions) and the undrained output queue overflows (output
        # evictions). If neither fired the test would not exercise the race.
        assert stats.dropped_packets > 0
        assert delivered > 0
    finally:
        session.close()


def test_realtime_session_discard_close_clears_queue_under_the_lock() -> None:
    """A discard=True close routes its queue-clear drops through ``_record_drops``.

    ``_clear_input_unlocked`` is the fourth drop site unified by the locking rule
    and runs only on the ``discard=True`` close path (not exercised by the
    contention test, which closes gracefully). A blocked analyzer keeps chunks
    queued so close() must clear and count them; this asserts they are counted
    under the lock (``session.error is None`` — a lock-free clear would raise in
    ``_record_drops``) and conserved (``dropped == submitted``, nothing delivered).
    """
    started = Event()
    release = Event()

    def factory(config: RealtimeConfig) -> _BlockingAnalyzer:
        return _BlockingAnalyzer(config, started=started, release=release)

    session = RealtimeSession(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",)),
        analyzer_factory=factory,
        max_queue_chunks=4,
    )
    frame = sine_wave(sample_rate_hz=16_000, duration_s=0.040).samples.astype(np.float32)
    try:
        # First chunk is pulled by the worker and blocks inside accept_samples;
        # the next three fill the queue and stay there until close clears them.
        session.enqueue_samples(frame)
        assert started.wait(timeout=1.0)
        submitted_queued = 3
        for _ in range(submitted_queued):
            session.enqueue_samples(frame)

        release.set()  # let the blocked worker finish its one in-flight chunk
        session.close(discard=True, timeout_s=2.0)

        assert session.error is None, f"worker raised: {session.error!r}"
        stats = session.stats()
        # The three queued chunks were cleared as drops; nothing was delivered
        # (the one in-flight chunk produced no packets — _BlockingAnalyzer's
        # inner analyzer needs more than a single 40ms frame to cross a boundary).
        assert stats.dropped_packets == submitted_queued
        assert stats.dropped_samples == submitted_queued * len(frame)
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
