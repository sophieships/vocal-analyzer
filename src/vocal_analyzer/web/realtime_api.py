"""Realtime WebSocket transport for local browser capture."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Mapping
from typing import Any, Final, cast

from anyio import BrokenResourceError, ClosedResourceError
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from vocal_analyzer.engine.audio import UnusableAudioError
from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.realtime.transport import decode_pcm_frame
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_VALIDATION_FAILED,
    format_pydantic_message,
)
from vocal_analyzer.web.realtime_connection import (
    RealtimeConnection,
    RecorderWriter,
    discard_connection,
    drain_disconnect_cleanup,
    finish_sender_task,
)
from vocal_analyzer.web.realtime_finalize import (
    CODE_REALTIME_AUDIO_INVALID,
    CODE_REALTIME_PROTOCOL,
    CODE_REALTIME_SESSION_LIMIT,
    CODE_REALTIME_TIMEOUT,
    finalize_after_analysis_failure,
    finalize_and_send_stop,
    send_control_error_and_close,
)
from vocal_analyzer.web.realtime_sessions import (
    DEFAULT_IDLE_TIMEOUT_S,
    DEFAULT_MAX_SESSION_DURATION_S,
    ActiveRealtimeSessionLimitError,
    RealtimeSessionClosedError,
    RealtimeSessionDurationExceededError,
    RealtimeSessionManager,
)
from vocal_analyzer.web.realtime_start import (
    config_from_start_message,
    finalize_intent_from_start_message,
    record_id_from_start_message,
    settings_from_start_message,
)
from vocal_analyzer.web.realtime_streaming import (
    RealtimeReceiveTimeoutError,
    RealtimeSenderClosedError,
    receive_realtime_message,
    send_session_packets,
)
from vocal_analyzer.web.security import is_same_origin, websocket_secret_matches

realtime_router = APIRouter()
realtime_session_manager = RealtimeSessionManager()
logger = logging.getLogger(__name__)

REALTIME_WS_PATH: Final[str] = "/realtime/ws"

_CONTROL_TYPES: Final[frozenset[str]] = frozenset({"start", "stop", "discard"})
REALTIME_START_TIMEOUT_S: Final[float] = DEFAULT_IDLE_TIMEOUT_S
REALTIME_IDLE_TIMEOUT_S: Final[float] = DEFAULT_IDLE_TIMEOUT_S
REALTIME_WALL_TIMEOUT_S: Final[float] = DEFAULT_MAX_SESSION_DURATION_S


@realtime_router.websocket(REALTIME_WS_PATH)
async def realtime_websocket(websocket: WebSocket) -> None:
    """Stream browser PCM into the realtime analyzer and emit preview packets.

    Server frames: ``started``, ``packet_batch``, then one ending: ``stopped``
    (with the job id), ``discarded`` or ``error``. When live analysis fails
    during a take of at least one second, ``interrupted`` (with an ``error``
    payload) precedes ``stopped``. ``docs/api/realtime.md`` has the shapes.
    """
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
    if not is_same_origin(websocket.headers.get("origin"), websocket.headers.get("host")) or (
        secret is not None and not websocket_secret_matches(protocols, secret)
    ):
        await websocket.close(code=1008)
        return
    connection: RealtimeConnection | None = None
    sender_task: asyncio.Task[None] | None = None
    sender_stop = asyncio.Event()
    wall_deadline_s = time.monotonic() + REALTIME_WALL_TIMEOUT_S
    try:
        while True:
            try:
                message = await receive_realtime_message(
                    websocket,
                    sender_task=sender_task,
                    idle_timeout_s=(
                        REALTIME_START_TIMEOUT_S if connection is None else REALTIME_IDLE_TIMEOUT_S
                    ),
                    wall_deadline_s=wall_deadline_s,
                )
            except RealtimeReceiveTimeoutError as exc:
                if connection is not None:
                    # An active session that hits the idle or absolute cap still
                    # finalizes the audio it already captured instead of dropping
                    # it; whichever cap fires, the recording is kept only when it
                    # is long enough to analyze (otherwise discarded as a timeout).
                    reason = "duration_cap" if exc.kind == "duration" else "idle_timeout"
                    await finalize_and_send_stop(
                        websocket,
                        connection,
                        sender_task,
                        sender_stop,
                        on_too_short="discard",
                        too_short_message=str(exc),
                        stopped_fields={"reason": reason},
                    )
                    return
                await send_control_error_and_close(
                    websocket,
                    sender_task=sender_task,
                    sender_stop=sender_stop,
                    code=CODE_REALTIME_TIMEOUT,
                    message=str(exc),
                )
                return
            except RealtimeSenderClosedError:
                if connection is not None and connection.session.error is not None:
                    await finalize_after_analysis_failure(
                        websocket, connection, sender_task, sender_stop
                    )
                    return
                if sender_task is not None:
                    await finish_sender_task(sender_task)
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
                        send_session_packets(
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
                    await send_control_error_and_close(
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
                    await finalize_and_send_stop(
                        websocket,
                        connection,
                        sender_task,
                        sender_stop,
                        on_too_short="discard",
                        too_short_message=str(exc),
                        stopped_fields={"reason": "duration_cap"},
                    )
                    return
                except RealtimeSessionClosedError as exc:
                    if connection.session.error is not None:
                        await finalize_after_analysis_failure(
                            websocket, connection, sender_task, sender_stop
                        )
                        return
                    await send_control_error_and_close(
                        websocket,
                        sender_task=sender_task,
                        sender_stop=sender_stop,
                        code=CODE_REALTIME_AUDIO_INVALID,
                        message=str(exc),
                    )
                    return
                except (UnusableAudioError, ValueError) as exc:
                    await send_control_error_and_close(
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
                    await send_control_error_and_close(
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
        await drain_disconnect_cleanup(connection, sender_task)


async def _handle_text_message(
    websocket: WebSocket,
    text: str,
    connection: RealtimeConnection | None,
    sender_task: asyncio.Task[None] | None,
    sender_stop: asyncio.Event,
) -> tuple[bool, RealtimeConnection | None]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        await send_control_error_and_close(
            websocket,
            sender_task=sender_task,
            sender_stop=sender_stop,
            code=CODE_REALTIME_PROTOCOL,
            message="Realtime control messages must be JSON objects.",
        )
        return True, connection
    if not isinstance(payload, Mapping):
        await send_control_error_and_close(
            websocket,
            sender_task=sender_task,
            sender_stop=sender_stop,
            code=CODE_REALTIME_PROTOCOL,
            message="Realtime control messages must be JSON objects.",
        )
        return True, connection

    message_type = payload.get("type")
    if message_type not in _CONTROL_TYPES:
        await send_control_error_and_close(
            websocket,
            sender_task=sender_task,
            sender_stop=sender_stop,
            code=CODE_REALTIME_PROTOCOL,
            message="Realtime control message type must be start, stop, or discard.",
        )
        return True, connection

    if message_type == "start":
        if connection is not None:
            await send_control_error_and_close(
                websocket,
                sender_task=sender_task,
                sender_stop=sender_stop,
                code=CODE_REALTIME_PROTOCOL,
                message="Realtime session has already started.",
            )
            return True, connection
        try:
            config = config_from_start_message(payload)
            settings = settings_from_start_message(payload)
            record_id = record_id_from_start_message(payload)
            recorder = PcmRecorder(
                sample_rate_hz=config.sample_rate_hz,
                channel_count=config.channel_count,
            )
            try:
                session = realtime_session_manager.create_session(config)
            except Exception:
                recorder.discard()
                raise
            hold, final_label = finalize_intent_from_start_message(payload)
            connection = RealtimeConnection(
                session=session,
                recorder=recorder,
                writer=RecorderWriter(recorder),
                settings=settings,
                hold_final_audio=hold,
                final_label=final_label,
                record_id=record_id,
            )
        except ValidationError as exc:
            await send_control_error_and_close(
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
            await send_control_error_and_close(
                websocket,
                sender_task=sender_task,
                sender_stop=sender_stop,
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                details={"message_type": "start"},
            )
            return True, connection
        except ActiveRealtimeSessionLimitError as exc:
            await send_control_error_and_close(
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
            await discard_connection(connection)
            return True, None
        return False, connection

    if message_type == "discard":
        sender_stop.set()
        if connection is not None:
            await discard_connection(connection)
        if sender_task is not None:
            await finish_sender_task(sender_task, cancel=True)
        await websocket.send_json({"type": "discarded"})
        await websocket.close(code=1000)
        return True, connection

    await finalize_and_send_stop(
        websocket,
        connection,
        sender_task,
        sender_stop,
        on_too_short="error",
    )
    return True, connection
