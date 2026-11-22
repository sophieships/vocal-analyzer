"""One realtime WebSocket connection's resources: the session, the recorder and
its ordered writer, and their teardown."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from dataclasses import dataclass

import numpy as np

from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.realtime_sessions import (
    RealtimeSession,
)

logger = logging.getLogger(__name__)


@dataclass
class RealtimeConnection:
    session: RealtimeSession
    recorder: PcmRecorder
    writer: RecorderWriter
    settings: AnalysisSettings
    final_audio_submitted: bool = False
    # Declared on start (finalize: {mode: "hold", label}): every finalize path
    # — explicit stop AND the idle/duration caps — creates a held job (WAV on
    # disk, analysis deferred to the Save decision) instead of submitting.
    hold_final_audio: bool = False
    final_label: str | None = None
    record_id: str | None = None


class RecorderWriter:
    """Persist recorder PCM through a single ordered background task.

    Persistence is off the critical path: the receive loop feeds the analyzer
    synchronously, then hands the frame to this writer without waiting. One
    consumer task drains an ordered FIFO, so WAV frames land in capture order;
    ``flush_and_join`` on finalize guarantees every frame is on disk before the
    held-take WAV is read.

    A write failure is captured and re-raised on the next ``submit`` or on
    ``flush_and_join`` rather than being silently dropped, so a failed recording
    surfaces to the client instead of finalizing a truncated WAV.
    """

    def __init__(self, recorder: PcmRecorder) -> None:
        self._recorder = recorder
        self._queue: asyncio.Queue[np.ndarray | None] = asyncio.Queue()
        self._error: Exception | None = None
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            item = await self._queue.get()
            if item is None:
                return
            try:
                await asyncio.to_thread(self._recorder.append_samples, item)
            except Exception as exc:
                # Exception, not BaseException: cancel() during an in-flight
                # write must propagate CancelledError so the task actually
                # cancels rather than storing the cancellation and finishing
                # "cleanly" (a stored CancelledError re-raised by submit/flush
                # would also bypass the finalize error handlers). Log at
                # capture: the discard/disconnect teardowns never re-read the
                # stored error, and a systemic disk failure must not vanish
                # just because that particular take was being thrown away.
                logger.exception("Realtime recorder writer failed to persist PCM.")
                self._error = exc
                return

    def submit(self, samples: np.ndarray) -> None:
        """Queue one frame for background persistence in submission order."""
        if self._error is not None:
            raise self._error
        self._queue.put_nowait(samples)

    async def flush_and_join(self) -> None:
        """Drain every queued frame to disk, then surface any write failure."""
        self._queue.put_nowait(None)
        await self._task
        if self._error is not None:
            raise self._error

    def cancel(self) -> None:
        """Request cancellation of the writer task (loop-thread, non-blocking)."""
        if not self._task.done():
            self._task.cancel()

    async def aclose(self) -> None:
        """Cancel the writer task and await its exit; idempotent."""
        self.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task


def _release_connection_resources(connection: RealtimeConnection) -> None:
    """Close the session (releasing its slot) and discard unsubmitted audio.

    Thread-safe and idempotent, so it is safe to call from the event loop (via
    ``discard_connection``) or from a detached teardown thread.
    """
    connection.session.close(discard=True)
    if not connection.final_audio_submitted:
        connection.recorder.discard()


async def discard_connection(connection: RealtimeConnection) -> None:
    # Stop the background PCM writer (loop-owned task) before the thread-side
    # teardown so it can't keep appending to a recorder that is being discarded.
    await connection.writer.aclose()
    await asyncio.to_thread(_release_connection_resources, connection)


def _teardown_connection_thread(connection: RealtimeConnection) -> None:
    """Detached-thread entry point for teardown that logs failures.

    A bare thread target would route any exception to the default thread
    excepthook (stderr, no context); wrap it so a rare recorder-discard failure
    on the disconnect path is logged through the module logger instead.
    """
    try:
        _release_connection_resources(connection)
    except Exception:
        logger.exception("Realtime detached connection teardown failed.")


async def drain_disconnect_cleanup(
    connection: RealtimeConnection | None,
    sender_task: asyncio.Task[None] | None,
) -> None:
    """Release connection resources, surviving handler cancellation.

    The teardown is normally awaited, so unsubmitted audio is discarded before
    the handler returns. Under the shipped uvicorn a client disconnect does not
    cancel the handler; it runs to its end. The handler is cancelled at server
    shutdown when a graceful-shutdown timeout is set, or on disconnect under
    another ASGI server. That cancels the awaited
    ``to_thread(_release_connection_resources, ...)`` (session close + recorder
    discard) before it runs, which would leak the session slot. Catch that
    cancellation and finish the (thread-safe, idempotent) teardown on a detached
    daemon thread asyncio cannot cancel, then propagate.
    """
    try:
        if connection is not None:
            await discard_connection(connection)
        if sender_task is not None:
            await finish_sender_task(sender_task, cancel=True)
    except asyncio.CancelledError:
        if connection is not None:
            # The loop-owned writer task must be cancelled from the loop thread
            # (the detached teardown thread cannot touch it); request it here so
            # it does not linger awaiting its queue after the handler is gone.
            connection.writer.cancel()
            threading.Thread(
                target=_teardown_connection_thread,
                args=(connection,),
                name="realtime-teardown",
                daemon=True,
            ).start()
        raise


async def finish_sender_task(
    sender_task: asyncio.Task[None],
    *,
    cancel: bool = False,
    timeout_s: float | None = None,
) -> None:
    if cancel:
        sender_task.cancel()
    try:
        if timeout_s is None:
            await sender_task
        else:
            await asyncio.wait_for(sender_task, timeout=timeout_s)
    except asyncio.CancelledError:
        return
    except TimeoutError:
        logger.warning("Timed out waiting for realtime sender task to finish.")
        sender_task.cancel()
        try:
            await sender_task
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Realtime sender task failed after cancellation.")
    except Exception:
        logger.exception("Realtime sender task failed during cleanup.")
