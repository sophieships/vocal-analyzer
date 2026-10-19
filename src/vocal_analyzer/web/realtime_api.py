"""Realtime WebSocket transport for local browser capture."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
import time
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from typing import Any, Final, cast

import numpy as np
from anyio import BrokenResourceError, ClosedResourceError
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from starlette.websockets import WebSocketState

from vocal_analyzer.engine.audio import AudioTooShortError, UnusableAudioError
from vocal_analyzer.realtime.models import (
    REALTIME_CONFIG_SCHEMA,
    REALTIME_PACKET_BATCH_TYPE,
    RealtimeConfig,
)
from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.realtime.transport import decode_pcm_frame
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_VALIDATION_FAILED,
    ApiError,
    format_pydantic_message,
)
from vocal_analyzer.web.realtime_sessions import (
    DEFAULT_IDLE_TIMEOUT_S,
    DEFAULT_MAX_SESSION_DURATION_S,
    ActiveRealtimeSessionLimitError,
    RealtimeSession,
    RealtimeSessionClosedError,
    RealtimeSessionDurationExceededError,
    RealtimeSessionManager,
)
from vocal_analyzer.web.security import is_same_origin_websocket, websocket_secret_matches

realtime_router = APIRouter()
realtime_session_manager = RealtimeSessionManager()
logger = logging.getLogger(__name__)

REALTIME_WS_PATH: Final[str] = "/realtime/ws"
CODE_REALTIME_PROTOCOL = "realtime_protocol_error"
CODE_REALTIME_AUDIO_INVALID = "realtime_audio_invalid"
CODE_REALTIME_SESSION_LIMIT = "realtime_session_limit"
CODE_REALTIME_TIMEOUT = "realtime_timeout"

_FINAL_ANALYSIS_KEYS: Final[frozenset[str]] = frozenset(
    {
        "profile",
        "goal_profile",
        "pitch_floor",
        "pitch_ceiling",
        "formant_mode",
        "adaptive_pitch",
        "optimize_formant_ceiling",
        "model",
        "backend",
        "sibilant_method",
        "alignment_backend",
        "alignment_language",
        "speaker_similarity_method",
        "speaker_reference",
    }
)
_CONTROL_TYPES: Final[frozenset[str]] = frozenset({"start", "stop", "discard"})
_FINAL_FILENAME: Final[str] = "realtime-session.wav"
REALTIME_START_TIMEOUT_S: Final[float] = DEFAULT_IDLE_TIMEOUT_S
REALTIME_IDLE_TIMEOUT_S: Final[float] = DEFAULT_IDLE_TIMEOUT_S
REALTIME_WALL_TIMEOUT_S: Final[float] = DEFAULT_MAX_SESSION_DURATION_S


@dataclass
class _RealtimeConnection:
    session: RealtimeSession
    recorder: PcmRecorder
    writer: _RecorderWriter
    settings: AnalysisSettings
    final_audio_submitted: bool = False
    # Declared on start (finalize: {mode: "hold", label}): every finalize path
    # — explicit stop AND the idle/duration caps — creates a held job (WAV on
    # disk, analysis deferred to the Save decision) instead of submitting.
    hold_final_audio: bool = False
    final_label: str | None = None
    record_id: str | None = None


class _RealtimeReceiveTimeoutError(RuntimeError):
    """Raised when a realtime WebSocket receive deadline expires.

    ``kind`` is ``"duration"`` for the absolute session/wall cap and ``"idle"``
    when the client simply stopped sending audio; callers use it to label the
    finalized session.
    """

    def __init__(self, message: str, *, kind: str) -> None:
        super().__init__(message)
        self.kind = kind


class _RealtimeSenderClosedError(RuntimeError):
    """Raised when the realtime packet sender finishes before a receive."""


class _RecorderWriter:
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


@realtime_router.websocket(REALTIME_WS_PATH)
async def realtime_websocket(websocket: WebSocket) -> None:
    """Stream browser PCM into the realtime analyzer and emit preview packets."""
    protocols = websocket.scope.get("subprotocols", [])
    # Accept first, so a refused handshake can close with 1008: closing before
    # accept surfaces to a browser as an opaque handshake failure (onclose code
    # 1006), while an accepted-then-closed socket delivers the policy-violation
    # code, letting the client name the missing access key or the origin
    # mismatch instead of a generic connection error. The accept echoes
    # `vocal-realtime` when offered (a browser fails the handshake when the
    # server picks none of the offered subprotocols) and never the credential
    # subprotocol; nothing is allocated or read until the check below passes.
    await websocket.accept(subprotocol="vocal-realtime" if "vocal-realtime" in protocols else None)
    secret = getattr(websocket.app.state, "shared_secret", None)
    if secret is not None and (
        not websocket_secret_matches(protocols, secret)
        or not is_same_origin_websocket(
            websocket.headers.get("origin"), websocket.headers.get("host")
        )
    ):
        await websocket.close(code=1008)
        return
    connection: _RealtimeConnection | None = None
    sender_task: asyncio.Task[None] | None = None
    sender_stop = asyncio.Event()
    wall_deadline_s = time.monotonic() + REALTIME_WALL_TIMEOUT_S
    try:
        while True:
            try:
                message = await _receive_realtime_message(
                    websocket,
                    sender_task=sender_task,
                    idle_timeout_s=(
                        REALTIME_START_TIMEOUT_S if connection is None else REALTIME_IDLE_TIMEOUT_S
                    ),
                    wall_deadline_s=wall_deadline_s,
                )
            except _RealtimeReceiveTimeoutError as exc:
                if connection is not None:
                    # An active session that hits the idle or absolute cap still
                    # finalizes the audio it already captured instead of dropping
                    # it; whichever cap fires, the recording is kept only when it
                    # is long enough to analyze (otherwise discarded as a timeout).
                    reason = "duration_cap" if exc.kind == "duration" else "idle_timeout"
                    await _finalize_and_send_stop(
                        websocket,
                        connection,
                        sender_task,
                        sender_stop,
                        on_too_short="discard",
                        timeout_message=str(exc),
                        stopped_fields={"reason": reason},
                    )
                    return
                await _send_control_error_and_close(
                    websocket,
                    sender_task=sender_task,
                    sender_stop=sender_stop,
                    code=CODE_REALTIME_TIMEOUT,
                    message=str(exc),
                )
                return
            except _RealtimeSenderClosedError:
                if sender_task is not None:
                    await _finish_sender_task(sender_task)
                    sender_task = None
                return
            if message.get("type") == "websocket.disconnect":
                return
            if "text" in message:
                should_close, connection = await _handle_text_message(
                    websocket,
                    message.get("text") or "",
                    connection,
                    sender_task,
                    sender_stop,
                )
                if connection is not None and sender_task is None:
                    sender_task = asyncio.create_task(
                        _send_session_packets(
                            websocket,
                            connection.session,
                            sender_stop,
                        )
                    )
                if should_close:
                    return
                continue
            if "bytes" in message:
                if connection is None:
                    await _send_control_error_and_close(
                        websocket,
                        sender_task=sender_task,
                        sender_stop=sender_stop,
                        code=CODE_REALTIME_PROTOCOL,
                        message="Send a start message before streaming audio.",
                    )
                    return
                try:
                    frame = message.get("bytes") or b""
                    interleaved, mono = decode_pcm_frame(
                        frame,
                        channel_count=connection.session.config.channel_count,
                    )
                    # Persistence and analysis are both O(1) hand-offs: the
                    # actual disk write happens on the ordered background writer,
                    # never on this receive loop, so live pitch/resonance feedback
                    # never waits behind a disk stall.
                    # Submit before enqueue so the frame that trips the duration
                    # cap is still captured — the cap finalizes what we recorded
                    # rather than discarding the user's last frame.
                    connection.writer.submit(interleaved)
                    connection.session.enqueue_samples(mono)
                except RealtimeSessionDurationExceededError as exc:
                    # Cap reached mid-stream: finalize what we captured rather
                    # than discarding the user's recording.
                    await _finalize_and_send_stop(
                        websocket,
                        connection,
                        sender_task,
                        sender_stop,
                        on_too_short="discard",
                        timeout_message=str(exc),
                        stopped_fields={"reason": "duration_cap"},
                    )
                    return
                except (
                    RealtimeSessionClosedError,
                    UnusableAudioError,
                    ValueError,
                ) as exc:
                    await _send_control_error_and_close(
                        websocket,
                        sender_task=sender_task,
                        sender_stop=sender_stop,
                        code=CODE_REALTIME_AUDIO_INVALID,
                        message=str(exc),
                    )
                    return
                except OSError as exc:
                    # The background writer surfaced a persistence failure via
                    # submit() (in practice writer errors are OSErrors from the
                    # disk write: decode_pcm_frame validates finiteness and
                    # channel alignment before frames reach the recorder, and
                    # recorder-lifecycle errors cannot occur while this loop is
                    # still consuming). Report it rather than silently dropping
                    # the recording.
                    logger.exception("Failed to persist realtime session audio.")
                    await _send_control_error_and_close(
                        websocket,
                        sender_task=sender_task,
                        sender_stop=sender_stop,
                        code=CODE_AUDIO_SAVE_FAILED,
                        message="Failed to save realtime session audio.",
                        details={"error": str(exc)},
                        close_code=1011,
                    )
                    return
    except WebSocketDisconnect:
        return
    finally:
        sender_stop.set()
        await _drain_disconnect_cleanup(connection, sender_task)


async def _handle_text_message(
    websocket: WebSocket,
    text: str,
    connection: _RealtimeConnection | None,
    sender_task: asyncio.Task[None] | None,
    sender_stop: asyncio.Event,
) -> tuple[bool, _RealtimeConnection | None]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        await _send_control_error_and_close(
            websocket,
            sender_task=sender_task,
            sender_stop=sender_stop,
            code=CODE_REALTIME_PROTOCOL,
            message="Realtime control messages must be JSON objects.",
        )
        return True, connection
    if not isinstance(payload, Mapping):
        await _send_control_error_and_close(
            websocket,
            sender_task=sender_task,
            sender_stop=sender_stop,
            code=CODE_REALTIME_PROTOCOL,
            message="Realtime control messages must be JSON objects.",
        )
        return True, connection

    message_type = payload.get("type")
    if message_type not in _CONTROL_TYPES:
        await _send_control_error_and_close(
            websocket,
            sender_task=sender_task,
            sender_stop=sender_stop,
            code=CODE_REALTIME_PROTOCOL,
            message="Realtime control message type must be start, stop, or discard.",
        )
        return True, connection

    if message_type == "start":
        if connection is not None:
            await _send_control_error_and_close(
                websocket,
                sender_task=sender_task,
                sender_stop=sender_stop,
                code=CODE_REALTIME_PROTOCOL,
                message="Realtime session has already started.",
            )
            return True, connection
        try:
            config = _config_from_start_message(payload)
            settings = _settings_from_start_message(payload)
            final = payload.get("finalize")
            record_id = final.get("record_id") if isinstance(final, Mapping) else None
            if record_id is not None and (
                not isinstance(record_id, str) or not 1 <= len(record_id) <= 64
            ):
                raise ValueError("record_id must be 1-64 characters")
            recorder = PcmRecorder(
                sample_rate_hz=config.sample_rate_hz,
                channel_count=config.channel_count,
            )
            try:
                session = realtime_session_manager.create_session(config)
            except Exception:
                recorder.discard()
                raise
            hold, final_label = _finalize_intent_from_start_message(payload)
            connection = _RealtimeConnection(
                session=session,
                recorder=recorder,
                writer=_RecorderWriter(recorder),
                settings=settings,
                hold_final_audio=hold,
                final_label=final_label,
                record_id=record_id,
            )
        except ValidationError as exc:
            await _send_control_error_and_close(
                websocket,
                sender_task=sender_task,
                sender_stop=sender_stop,
                code=CODE_VALIDATION_FAILED,
                message=(
                    format_pydantic_message(cast(list[dict[str, Any]], exc.errors()))
                    or "validation failed"
                ),
                details={"message_type": "start"},
            )
            return True, connection
        except ValueError as exc:
            await _send_control_error_and_close(
                websocket,
                sender_task=sender_task,
                sender_stop=sender_stop,
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                details={"message_type": "start"},
            )
            return True, connection
        except ActiveRealtimeSessionLimitError as exc:
            await _send_control_error_and_close(
                websocket,
                sender_task=sender_task,
                sender_stop=sender_stop,
                code=CODE_REALTIME_SESSION_LIMIT,
                message=str(exc),
                close_code=1013,
            )
            return True, connection
        # Build the ack outside the try so a payload bug (e.g. in to_dict())
        # surfaces loudly instead of being misread as a client disconnect.
        started_message = {
            "type": "started",
            "config": connection.session.config.to_dict(),
        }
        try:
            await websocket.send_json(started_message)
        except (BrokenResourceError, ClosedResourceError, RuntimeError, WebSocketDisconnect):
            # The client vanished in the window between a successful
            # create_session() and this acknowledgement. Every other send in
            # this module is guarded; this one was not, so the raise used to
            # propagate before ``connection`` was returned to the caller — its
            # ``finally`` then tore down ``None`` and permanently leaked the
            # manager slot (capped at 2), the daemon worker thread, and the
            # recorder's temp .pcm file. Tear the just-created session down here
            # and report it as already handled (connection=None) so the caller
            # closes without double cleanup.
            logger.debug(
                "Client disconnected during the realtime started ack; "
                "tearing down the just-created session."
            )
            await _discard_connection(connection)
            return True, None
        return False, connection

    if message_type == "discard":
        sender_stop.set()
        if connection is not None:
            await _discard_connection(connection)
        if sender_task is not None:
            await _finish_sender_task(sender_task, cancel=True)
        await websocket.send_json({"type": "discarded"})
        await websocket.close(code=1000)
        return True, connection

    await _finalize_and_send_stop(
        websocket,
        connection,
        sender_task,
        sender_stop,
        on_too_short="error",
    )
    return True, connection


def _finalize_intent_from_start_message(
    payload: Mapping[str, Any],
) -> tuple[bool, str | None]:
    """Parse the optional ``finalize`` block of a start message.

    ``{"finalize": {"mode": "hold", "label": "Pitch glide"}}`` asks every
    finalize path to create a held job named for the session. Anything other
    than ``mode: "hold"`` (including the block being absent or malformed)
    keeps the default submit-on-stop behaviour.
    """
    raw = payload.get("finalize")
    if not isinstance(raw, Mapping) or raw.get("mode") != "hold":
        return False, None
    label = raw.get("label")
    if not isinstance(label, str):
        return True, None
    label = label.strip()[:120]
    return True, label or None


def _config_from_start_message(payload: Mapping[str, Any]) -> RealtimeConfig:
    raw_config = payload.get("config")
    if raw_config is None:
        raw_config = {
            key: value
            for key, value in payload.items()
            if key != "type" and key not in _FINAL_ANALYSIS_KEYS
        }
    if not isinstance(raw_config, Mapping):
        raise ValueError("config must be an object")
    config_payload = {
        key: value for key, value in raw_config.items() if key not in _FINAL_ANALYSIS_KEYS
    }
    config_payload.setdefault("schema_version", REALTIME_CONFIG_SCHEMA)
    return RealtimeConfig.from_dict(config_payload)


def _settings_from_start_message(payload: Mapping[str, Any]) -> AnalysisSettings:
    raw_config = payload.get("config")
    sources = [payload]
    if isinstance(raw_config, Mapping):
        sources.insert(0, raw_config)
    settings_payload: dict[str, Any] = {}
    for source in sources:
        _copy_if_present(source, settings_payload, "profile", "goal_profile")
        _copy_if_present(source, settings_payload, "goal_profile", "goal_profile")
        _copy_if_present(source, settings_payload, "pitch_floor_hz", "pitch_floor")
        _copy_if_present(source, settings_payload, "pitch_ceiling_hz", "pitch_ceiling")
        for key in (
            "pitch_floor",
            "pitch_ceiling",
            "formant_mode",
            "adaptive_pitch",
            "optimize_formant_ceiling",
            "model",
            "backend",
            "goal_profile",
            "sibilant_method",
            "alignment_backend",
            "alignment_language",
            "speaker_similarity_method",
            "speaker_reference",
        ):
            _copy_if_present(source, settings_payload, key, key)
    return AnalysisSettings(**settings_payload)


def _copy_if_present(
    source: Mapping[str, Any],
    destination: dict[str, Any],
    source_key: str,
    destination_key: str,
) -> None:
    if source_key in source:
        destination[destination_key] = source[source_key]


def _finalize_and_submit(
    recorder: PcmRecorder,
    settings: AnalysisSettings,
    *,
    hold: bool = False,
    label: str | None = None,
    record_id: str | None = None,
) -> str:
    wav_path = recorder.finalize_wav()
    return analysis_runtime.submit_analysis_job_from_audio(
        wav_path,
        filename=_FINAL_FILENAME,
        settings=settings,
        move_audio=True,
        hold=hold,
        label=label,
        record_id=record_id,
    )


async def _finalize_and_send_stop(
    websocket: WebSocket,
    connection: _RealtimeConnection | None,
    sender_task: asyncio.Task[None] | None,
    sender_stop: asyncio.Event,
    *,
    on_too_short: str = "error",
    timeout_message: str | None = None,
    stopped_fields: dict[str, Any] | None = None,
) -> None:
    """Drain queued work, finalize the WAV, submit the job, and send ``stopped``.

    Shared by the explicit ``stop`` control and the idle/duration caps. The
    sender is finished first, so error branches can send directly. ``on_too_short``
    selects what happens when the recording is too short to analyze:

    - ``"error"`` (explicit stop): surface ``realtime_audio_invalid`` for a
      too-short, empty, or otherwise invalid recording.
    - ``"discard"`` (caps): drop a too-short/empty recording — the caller's
      ``finally`` discards the recorder — and report ``realtime_timeout`` with
      ``timeout_message``, rather than a confusing "recording too short" on an
      automatic cap. Other invalid-recording errors are still surfaced as
      ``realtime_audio_invalid`` so they are not mislabeled as a timeout.

    ``stopped_fields`` are merged into a successful ``stopped`` frame (e.g. the
    cap ``reason``).
    """
    sender_stop.set()
    if connection is not None:
        await asyncio.to_thread(connection.session.close, discard=False)
    if sender_task is not None:
        await _finish_sender_task(sender_task, timeout_s=2.0)
    if connection is None:
        await websocket.send_json({"type": "stopped"})
        await websocket.close(code=1000)
        return
    try:
        # Flush every queued PCM frame to disk before reading the WAV, so the
        # held take is complete; a surfaced writer error aborts finalize here.
        await connection.writer.flush_and_join()
        job_id = await asyncio.to_thread(
            _finalize_and_submit,
            connection.recorder,
            connection.settings,
            hold=connection.hold_final_audio,
            label=connection.final_label,
            record_id=connection.record_id,
        )
        connection.final_audio_submitted = True
    except (AudioTooShortError, UnusableAudioError) as exc:
        # Too short / empty to analyze. On a cap, drop it (the caller's finally
        # discards the recorder) and report the timeout that triggered the cap;
        # on an explicit stop, report it as an invalid recording.
        if on_too_short == "discard":
            code, error_message = CODE_REALTIME_TIMEOUT, timeout_message or str(exc)
        else:
            code, error_message = CODE_REALTIME_AUDIO_INVALID, str(exc)
        await _send_error_and_close(websocket, code, error_message)
        return
    except ValueError as exc:
        # An invalid recording that is not a too-short/empty cap — surface it as
        # an invalid recording rather than mislabeling it as a timeout.
        await _send_error_and_close(websocket, CODE_REALTIME_AUDIO_INVALID, str(exc))
        return
    except OSError as exc:
        logger.exception("Failed to save realtime session audio.")
        await _send_error_and_close(
            websocket,
            CODE_AUDIO_SAVE_FAILED,
            "Failed to save realtime session audio.",
            details={"error": str(exc)},
            close_code=1011,
        )
        return
    except Exception as exc:
        logger.exception("Failed to create realtime analysis job.")
        await _send_error_and_close(
            websocket,
            CODE_AUDIO_SAVE_FAILED,
            "Failed to create realtime analysis job.",
            details={"error": str(exc)},
            close_code=1011,
        )
        return
    if websocket.application_state != WebSocketState.CONNECTED:
        # A sender-initiated close during the drain (e.g. a worker error closing
        # the socket) may have already closed it; the job is submitted, so stop.
        return
    message: dict[str, Any] = {"type": "stopped", "job_id": job_id}
    if connection.hold_final_audio:
        # The client decides this job's fate: analyze (save) or delete.
        message["held"] = True
    if stopped_fields:
        message.update(stopped_fields)
    await websocket.send_json(message)
    await websocket.close(code=1000)


async def _receive_realtime_message(
    websocket: WebSocket,
    *,
    sender_task: asyncio.Task[None] | None = None,
    idle_timeout_s: float,
    wall_deadline_s: float,
) -> MutableMapping[str, Any]:
    remaining_wall_s = wall_deadline_s - time.monotonic()
    if remaining_wall_s <= 0:
        raise _RealtimeReceiveTimeoutError("Realtime session duration exceeded.", kind="duration")
    timeout_s = min(idle_timeout_s, remaining_wall_s)
    if sender_task is None:
        try:
            return await asyncio.wait_for(websocket.receive(), timeout=timeout_s)
        except TimeoutError as exc:
            if time.monotonic() >= wall_deadline_s:
                raise _RealtimeReceiveTimeoutError(
                    "Realtime session duration exceeded.", kind="duration"
                ) from exc
            raise _RealtimeReceiveTimeoutError(
                "Realtime session timed out waiting for audio.", kind="idle"
            ) from exc

    receive_task = asyncio.create_task(websocket.receive())
    try:
        done, _pending = await asyncio.wait(
            {receive_task, sender_task},
            timeout=timeout_s,
            return_when=asyncio.FIRST_COMPLETED,
        )
    except BaseException:
        receive_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await receive_task
        raise

    if not done:
        receive_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await receive_task
        if time.monotonic() >= wall_deadline_s:
            raise _RealtimeReceiveTimeoutError(
                "Realtime session duration exceeded.", kind="duration"
            )
        raise _RealtimeReceiveTimeoutError(
            "Realtime session timed out waiting for audio.", kind="idle"
        )
    if sender_task in done:
        if not receive_task.done():
            receive_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await receive_task
        raise _RealtimeSenderClosedError
    return receive_task.result()


def _release_connection_resources(connection: _RealtimeConnection) -> None:
    """Close the session (releasing its slot) and discard unsubmitted audio.

    Thread-safe and idempotent, so it is safe to call from the event loop (via
    ``_discard_connection``) or from a detached teardown thread.
    """
    connection.session.close(discard=True)
    if not connection.final_audio_submitted:
        connection.recorder.discard()


async def _discard_connection(connection: _RealtimeConnection) -> None:
    # Stop the background PCM writer (loop-owned task) before the thread-side
    # teardown so it can't keep appending to a recorder that is being discarded.
    await connection.writer.aclose()
    await asyncio.to_thread(_release_connection_resources, connection)


def _teardown_connection_thread(connection: _RealtimeConnection) -> None:
    """Detached-thread entry point for teardown that logs failures.

    A bare thread target would route any exception to the default thread
    excepthook (stderr, no context); wrap it so a rare recorder-discard failure
    on the disconnect path is logged through the module logger instead.
    """
    try:
        _release_connection_resources(connection)
    except Exception:
        logger.exception("Realtime detached connection teardown failed.")


async def _drain_disconnect_cleanup(
    connection: _RealtimeConnection | None,
    sender_task: asyncio.Task[None] | None,
) -> None:
    """Release connection resources, surviving handler cancellation.

    On a clean exit the teardown is awaited normally (so unsubmitted audio is
    discarded synchronously before the handler returns). On client disconnect
    the ASGI server cancels this handler task, which cancels the awaited
    ``to_thread(_release_connection_resources, ...)`` (session close + recorder
    discard) before it runs — permanently leaking the session slot. Catch that
    cancellation and finish the (thread-safe, idempotent) teardown on a detached
    daemon thread asyncio cannot cancel, then propagate.
    """
    try:
        if connection is not None:
            await _discard_connection(connection)
        if sender_task is not None:
            await _finish_sender_task(sender_task, cancel=True)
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


async def _finish_sender_task(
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


async def _send_session_packets(
    websocket: WebSocket,
    session: RealtimeSession,
    stop_event: asyncio.Event,
) -> None:
    while not stop_event.is_set() or session.has_pending_output:
        # One send per drain: a frame per packet meant one WebSocket write per
        # packet. At steady state a 5 ms poll finds 0-1 packets, so the win is
        # bursts — whenever the worker enqueues several packets between polls
        # (startup, backpressure recovery, a slow reader), they now ride a
        # single ``packet_batch`` frame instead of N writes, with identical
        # wire data. The client fans the batch back out to per-packet
        # ``onPacket`` callbacks.
        packets = session.drain_packets()
        if packets:
            if websocket.application_state != WebSocketState.CONNECTED:
                return
            try:
                await websocket.send_json(
                    {
                        "type": REALTIME_PACKET_BATCH_TYPE,
                        "packets": [packet.to_dict() for packet in packets],
                    }
                )
            except (
                BrokenResourceError,
                ClosedResourceError,
                RuntimeError,
                WebSocketDisconnect,
            ):
                return
        error = session.error
        if error is not None:
            await _send_error_and_close(
                websocket,
                CODE_REALTIME_AUDIO_INVALID,
                f"Realtime analysis failed: {error}",
                close_code=1011,
            )
            return
        await asyncio.sleep(0.005)


async def _send_control_error_and_close(
    websocket: WebSocket,
    code: str,
    message: str,
    *,
    sender_task: asyncio.Task[None] | None,
    sender_stop: asyncio.Event,
    details: dict[str, Any] | None = None,
    close_code: int = 1008,
) -> None:
    sender_stop.set()
    if sender_task is not None:
        await _finish_sender_task(sender_task, cancel=True)
    await _send_error_and_close(
        websocket,
        code,
        message,
        details=details,
        close_code=close_code,
    )


async def _send_error_and_close(
    websocket: WebSocket,
    code: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
    close_code: int = 1008,
) -> None:
    if websocket.application_state != WebSocketState.CONNECTED:
        return
    try:
        await websocket.send_json(
            {
                "type": "error",
                "error": ApiError(
                    code=code,
                    message=message,
                    status=400,
                    details=details,
                ).to_payload(),
            }
        )
    except (BrokenResourceError, ClosedResourceError, RuntimeError, WebSocketDisconnect):
        return
    try:
        await websocket.close(code=close_code)
    except (BrokenResourceError, ClosedResourceError, RuntimeError, WebSocketDisconnect):
        return
