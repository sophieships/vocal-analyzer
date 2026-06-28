"""Per-connection realtime session lifecycle and backpressure."""

from __future__ import annotations

import contextlib
import logging
import queue
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock, Thread, current_thread, get_ident
from typing import Final, NamedTuple

import numpy as np

from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import (
    RealtimeConfig,
    RealtimePacket,
    RealtimeReasonCode,
    RealtimeStatus,
)

DEFAULT_MAX_QUEUE_CHUNKS: Final[int] = 8
DEFAULT_MAX_OUTPUT_PACKETS: Final[int] = 128
DEFAULT_MAX_SESSION_DURATION_S: Final[float] = 10 * 60.0
DEFAULT_IDLE_TIMEOUT_S: Final[float] = 30.0
DEFAULT_MAX_ACTIVE_SESSIONS: Final[int] = 2

logger = logging.getLogger(__name__)

AnalyzerFactory = Callable[[RealtimeConfig], StreamingAnalyzer]


class RealtimeSessionError(RuntimeError):
    """Base class for realtime session lifecycle errors."""


class RealtimeSessionClosedError(RealtimeSessionError):
    """Raised when callers enqueue audio after a session is closed."""


class RealtimeSessionDurationExceededError(RealtimeSessionError):
    """Raised when a stream exceeds the configured v1 session duration."""


class ActiveRealtimeSessionLimitError(RealtimeSessionError):
    """Raised when the process-level realtime session limit is reached."""


class _PcmChunk(NamedTuple):
    samples: np.ndarray
    timestamp_s: float


@dataclass(frozen=True)
class RealtimeSessionStats:
    """Snapshot of queue and worker state for a realtime session."""

    queue_depth: int
    dropped_packets: int
    dropped_samples: int
    received_samples: int
    analysis_latency_ms: float
    closed: bool


class RealtimeSession:
    """Own the worker thread and bounded queues for one WebSocket connection.

    Threading / locking discipline
    ------------------------------
    Two threads touch this object: the transport thread (the WebSocket
    handler, via ``enqueue_samples``/``drain_packets``/``close``) and the
    single analysis worker thread (``_worker_loop``).

    One rule governs all shared mutable counters (``_dropped_packets``,
    ``_dropped_samples``, ``_in_flight``, ``_received_samples``,
    ``_analysis_latency_ms``, ``_error``, ``_closed``): **every read and
    write happens while ``self._lock`` is held.** Every acquisition goes
    through ``_guarded_lock`` (a context manager that records the owning
    thread), and all drop-counter mutations funnel through ``_record_drops``
    (input *and* output paths), which asserts the *current* thread owns the
    lock — so the two put paths can never diverge into the lock-free / locked
    asymmetry that previously existed (the input path mutated the counters
    lock-free while the output path took the lock).

    Helpers suffixed ``_unlocked`` (``_put_input_chunk_unlocked``,
    ``_clear_input_unlocked``, ``_stats_unlocked``) require the *caller* to
    already hold the lock (via ``_guarded_lock``); helpers entered without it
    (``_put_output_packet`` from the worker, ``_enqueue_sentinel_lossy`` from
    ``close``) take it themselves. The bounded ``queue.Queue``
    objects are internally synchronised and are deliberately not guarded by
    ``self._lock``; only the counters around them are.

    The wrapped :class:`StreamingAnalyzer` is NOT thread-safe and is owned
    by the worker thread alone — only ``_worker_loop`` calls
    ``self._analyzer`` (see ``StreamingAnalyzer``'s single-owner contract).
    """

    def __init__(
        self,
        config: RealtimeConfig,
        *,
        analyzer_factory: AnalyzerFactory = StreamingAnalyzer,
        max_queue_chunks: int = DEFAULT_MAX_QUEUE_CHUNKS,
        max_output_packets: int = DEFAULT_MAX_OUTPUT_PACKETS,
        max_duration_s: float = DEFAULT_MAX_SESSION_DURATION_S,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        if max_queue_chunks < 1:
            raise ValueError("max_queue_chunks must be positive")
        if max_output_packets < 1:
            raise ValueError("max_output_packets must be positive")
        if max_duration_s <= 0:
            raise ValueError("max_duration_s must be positive")
        self.config = config
        self._analyzer = analyzer_factory(config)
        self._max_duration_s = max_duration_s
        self._on_close = on_close
        self._input_queue: queue.Queue[_PcmChunk | None] = queue.Queue(maxsize=max_queue_chunks)
        self._output_queue: queue.Queue[RealtimePacket] = queue.Queue(maxsize=max_output_packets)
        self._lock = Lock()
        # Thread identity currently holding ``self._lock`` via ``_guarded_lock``
        # (``None`` when free). Lets ``_record_drops`` assert that *this* thread
        # holds the lock — a plain ``Lock`` has no owner concept, so a bare
        # non-blocking-acquire probe could not tell "this thread holds it" from
        # "another thread holds it".
        self._lock_owner_ident: int | None = None
        self._closed = False
        self._close_notified = False
        self._in_flight = 0
        self._received_samples = 0
        self._dropped_packets = 0
        self._dropped_samples = 0
        self._analysis_latency_ms = 0.0
        self._error: BaseException | None = None
        self._worker = Thread(
            target=self._worker_loop,
            name="realtime-analysis-worker",
            daemon=True,
        )
        self._worker.start()

    @property
    def closed(self) -> bool:
        with self._guarded_lock():
            return self._closed

    @property
    def error(self) -> BaseException | None:
        with self._guarded_lock():
            return self._error

    @property
    def has_pending_output(self) -> bool:
        return not self._output_queue.empty()

    def stats(self) -> RealtimeSessionStats:
        with self._guarded_lock():
            return self._stats_unlocked()

    def enqueue_pcm(self, frame: bytes) -> RealtimeSessionStats:
        """Decode and enqueue a binary little-endian float32 PCM frame."""
        samples = decode_float32_pcm(
            frame,
            channel_count=self.config.channel_count,
        )
        return self.enqueue_samples(samples)

    def enqueue_samples(self, samples: np.ndarray) -> RealtimeSessionStats:
        """Enqueue already-decoded mono samples for analysis.

        Lets the WebSocket handler decode a frame once and feed both the
        recorder and the analyzer without re-decoding (see ``decode_pcm_frame``).
        """
        mono = np.asarray(samples, dtype=np.float32)
        if mono.ndim != 1:
            raise ValueError("samples must be a mono 1-D array")
        with self._guarded_lock():
            if self._closed:
                raise RealtimeSessionClosedError("realtime session is closed")
            timestamp_s = self._received_samples / self.config.sample_rate_hz
            next_sample_count = self._received_samples + len(mono)
            if next_sample_count / self.config.sample_rate_hz > self._max_duration_s:
                raise RealtimeSessionDurationExceededError("realtime session duration exceeded")
            self._received_samples = next_sample_count
            self._put_input_chunk_unlocked(_PcmChunk(samples=mono, timestamp_s=timestamp_s))
            return self._stats_unlocked()

    def drain_packets(self, *, limit: int | None = None) -> list[RealtimePacket]:
        """Return currently available analyzed packets without blocking."""
        packets: list[RealtimePacket] = []
        while limit is None or len(packets) < limit:
            try:
                packets.append(self._output_queue.get_nowait())
            except queue.Empty:
                break
        return packets

    def wait_until_idle(self, *, timeout_s: float = 2.0) -> bool:
        """Wait until queued work and in-flight analysis have drained."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            with self._guarded_lock():
                if self._input_queue.empty() and self._in_flight == 0:
                    return True
            time.sleep(0.005)
        return False

    def close(self, *, discard: bool = True, timeout_s: float = 2.0) -> None:
        """Stop the worker and release queue memory.

        ``discard=False`` lets the worker consume already queued chunks before
        seeing the sentinel, which is useful for a graceful user stop. Disconnect
        and discard paths use the default to shed buffered audio immediately.
        """
        with self._guarded_lock():
            if self._closed:
                should_notify = False
            else:
                self._closed = True
                should_notify = True
                if discard:
                    self._clear_input_unlocked()
        if should_notify and self._worker.is_alive():
            if discard:
                self._enqueue_sentinel_lossy()
            else:
                self._enqueue_sentinel_gracefully(timeout_s=timeout_s)
        if should_notify:
            self._notify_closed_once()
        if self._worker is not current_thread():
            self._worker.join(timeout=timeout_s)
        if discard:
            with self._guarded_lock():
                self._clear_input_unlocked()
            self._clear_output()

    def _worker_loop(self) -> None:
        while True:
            item = self._input_queue.get()
            if item is None:
                self._input_queue.task_done()
                return
            with self._guarded_lock():
                self._in_flight += 1
            try:
                packets = self._analyzer.accept_samples(
                    item.samples,
                    sample_rate_hz=self.config.sample_rate_hz,
                    timestamp_s=item.timestamp_s,
                )
                for packet in packets:
                    self._put_output_packet(self._packet_with_status(packet))
            except BaseException as exc:
                # Capture for the transport thread to surface to the client, but
                # also log here: if the client has already disconnected, that is
                # the only record of why the worker stopped — including a
                # ``_record_drops`` locking-contract AssertionError.
                logger.exception("Realtime analysis worker stopped on an unhandled error.")
                with self._guarded_lock():
                    self._error = exc
                return
            finally:
                with self._guarded_lock():
                    self._in_flight = max(0, self._in_flight - 1)
                self._input_queue.task_done()

    def _packet_with_status(self, packet: RealtimePacket) -> RealtimePacket:
        with self._guarded_lock():
            self._analysis_latency_ms = packet.status.analysis_latency_ms
            status = RealtimeStatus(
                analysis_latency_ms=packet.status.analysis_latency_ms,
                queue_depth=self._input_queue.qsize(),
                dropped_packets=self._dropped_packets,
                dropped_samples=self._dropped_samples,
                reasons=_status_reasons(
                    packet.status.reasons,
                    queue_depth=self._input_queue.qsize(),
                    dropped_packets=self._dropped_packets,
                ),
            )
        return RealtimePacket(
            packet_index=packet.packet_index,
            timestamp_s=packet.timestamp_s,
            input=packet.input,
            frame=packet.frame,
            rolling=packet.rolling,
            sibilants=packet.sibilants,
            quality=packet.quality,
            resonance=packet.resonance,
            exercise=packet.exercise,
            status=status,
            schema_version=packet.schema_version,
        )

    @contextmanager
    def _guarded_lock(self) -> Iterator[None]:
        """Acquire ``self._lock`` and record the owning thread for the hold.

        Every acquisition of ``self._lock`` goes through here so ``_record_drops``
        can verify the *current* thread holds it (a plain ``Lock`` has no owner
        identity). Acquisitions never nest on one thread (``Lock`` is
        non-reentrant), so a single owner slot is sufficient.
        """
        with self._lock:
            self._lock_owner_ident = get_ident()
            try:
                yield
            finally:
                self._lock_owner_ident = None

    def _record_drops(self, *, packets: int = 0, samples: int = 0) -> None:
        """Add to the drop counters; the single mutation point for both paths.

        The one locking rule (see the class docstring): drop counters are only
        ever mutated while the current thread holds ``self._lock``. Assert it so
        the lock-free input path and the locked output path can never drift apart
        again — if a future caller mutates the counters off-lock (racing the
        worker thread), this fails loudly instead.
        """
        if self._lock_owner_ident != get_ident():
            raise AssertionError(
                "_record_drops must be called while the current thread holds "
                "self._lock (drop counters mutate only under the session lock)"
            )
        self._dropped_packets += packets
        self._dropped_samples += samples

    def _put_input_chunk_unlocked(self, chunk: _PcmChunk) -> None:
        try:
            self._input_queue.put_nowait(chunk)
            return
        except queue.Full:
            pass
        try:
            stale = self._input_queue.get_nowait()
        except queue.Empty:
            stale = None
        if isinstance(stale, _PcmChunk):
            self._input_queue.task_done()
            self._record_drops(packets=1, samples=len(stale.samples))
        self._input_queue.put_nowait(chunk)

    def _put_output_packet(self, packet: RealtimePacket) -> None:
        try:
            self._output_queue.put_nowait(packet)
            return
        except queue.Full:
            pass
        with contextlib.suppress(queue.Empty):
            self._output_queue.get_nowait()
        with self._guarded_lock():
            self._record_drops(packets=1)
        self._output_queue.put_nowait(packet)

    def _enqueue_sentinel_gracefully(self, *, timeout_s: float) -> None:
        try:
            self._input_queue.put(None, timeout=timeout_s)
        except queue.Full:
            self._enqueue_sentinel_lossy()

    def _enqueue_sentinel_lossy(self) -> None:
        while True:
            try:
                self._input_queue.put_nowait(None)
                return
            except queue.Full:
                try:
                    stale = self._input_queue.get_nowait()
                except queue.Empty:
                    continue
                if isinstance(stale, _PcmChunk):
                    self._input_queue.task_done()
                    with self._guarded_lock():
                        self._record_drops(packets=1, samples=len(stale.samples))
                elif stale is None:
                    self._input_queue.task_done()

    def _clear_input_unlocked(self) -> None:
        while True:
            try:
                item = self._input_queue.get_nowait()
            except queue.Empty:
                return
            if isinstance(item, _PcmChunk):
                self._record_drops(packets=1, samples=len(item.samples))
            self._input_queue.task_done()

    def _clear_output(self) -> None:
        while True:
            try:
                self._output_queue.get_nowait()
            except queue.Empty:
                return

    def _stats_unlocked(self) -> RealtimeSessionStats:
        return RealtimeSessionStats(
            queue_depth=self._input_queue.qsize(),
            dropped_packets=self._dropped_packets,
            dropped_samples=self._dropped_samples,
            received_samples=self._received_samples,
            analysis_latency_ms=self._analysis_latency_ms,
            closed=self._closed,
        )

    def _notify_closed_once(self) -> None:
        callback = self._on_close
        if callback is None:
            return
        with self._guarded_lock():
            if self._close_notified:
                return
            self._close_notified = True
        callback()


class RealtimeSessionManager:
    """Bound active realtime sessions for the local web server."""

    def __init__(
        self,
        *,
        max_active_sessions: int = DEFAULT_MAX_ACTIVE_SESSIONS,
        session_factory: Callable[..., RealtimeSession] = RealtimeSession,
    ) -> None:
        if max_active_sessions < 1:
            raise ValueError("max_active_sessions must be positive")
        self._max_active_sessions = max_active_sessions
        self._session_factory = session_factory
        self._lock = Lock()
        self._active_sessions = 0

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active_sessions

    def create_session(self, config: RealtimeConfig, **kwargs: object) -> RealtimeSession:
        with self._lock:
            if self._active_sessions >= self._max_active_sessions:
                raise ActiveRealtimeSessionLimitError("too many active realtime sessions")
            self._active_sessions += 1
        released = False

        def release_once() -> None:
            nonlocal released
            with self._lock:
                if released:
                    return
                released = True
                self._active_sessions = max(0, self._active_sessions - 1)

        try:
            return self._session_factory(config, on_close=release_once, **kwargs)
        except BaseException:
            release_once()
            raise


def decode_pcm_frame(frame: bytes, *, channel_count: int) -> tuple[np.ndarray, np.ndarray]:
    """Decode interleaved little-endian float32 PCM once.

    Returns ``(interleaved, mono)``: the interleaved array preserves the source
    channel layout for the recorder, while ``mono`` is the downmix the realtime
    analyzer consumes. Decoding both from a single ``frombuffer``/finiteness
    pass avoids decoding each frame twice on the WebSocket hot path.

    For ``channel_count == 1`` the two results are the same read-only view over
    the source frame buffer (no copy), so callers must treat ``mono`` as
    read-only and must not mutate it in place. For multi-channel input ``mono``
    is a fresh writable array.
    """
    if not frame:
        raise ValueError("audio frame must not be empty")
    if len(frame) % np.dtype("<f4").itemsize:
        raise ValueError("audio frame must contain little-endian float32 PCM samples")
    interleaved = np.frombuffer(frame, dtype="<f4")
    if not np.all(np.isfinite(interleaved)):
        raise ValueError("audio frame samples must be finite")
    if channel_count > 1:
        if len(interleaved) % channel_count:
            raise ValueError("audio frame sample count must align to channel_count")
        mono = interleaved.reshape(-1, channel_count).mean(axis=1).astype(np.float32)
    else:
        mono = np.asarray(interleaved, dtype=np.float32)
    return interleaved, mono


def decode_float32_pcm(frame: bytes, *, channel_count: int) -> np.ndarray:
    """Decode interleaved little-endian float32 PCM and downmix to mono."""
    return decode_pcm_frame(frame, channel_count=channel_count)[1]


def _status_reasons(
    existing: tuple[RealtimeReasonCode, ...],
    *,
    queue_depth: int,
    dropped_packets: int,
) -> tuple[RealtimeReasonCode, ...]:
    reasons = list(existing)
    if queue_depth > 0 and "queue_backpressure" not in reasons:
        reasons.append("queue_backpressure")
    if dropped_packets > 0 and "dropped_packets" not in reasons:
        reasons.append("dropped_packets")
    return tuple(reasons)
