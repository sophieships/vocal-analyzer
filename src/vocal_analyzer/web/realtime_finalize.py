"""How a realtime take ends: finalize the recorded audio into a job and send
``stopped``, or reply with an error and close."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Final

from anyio import BrokenResourceError, ClosedResourceError
from fastapi import WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from vocal_analyzer.engine.audio import AudioTooShortError, UnusableAudioError
from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    ApiError,
)
from vocal_analyzer.web.realtime_connection import (
    RealtimeConnection,
    finish_sender_task,
)

logger = logging.getLogger(__name__)
CODE_REALTIME_PROTOCOL = "realtime_protocol_error"
CODE_REALTIME_AUDIO_INVALID = "realtime_audio_invalid"
CODE_REALTIME_SESSION_LIMIT = "realtime_session_limit"
CODE_REALTIME_TIMEOUT = "realtime_timeout"
_FINAL_FILENAME: Final[str] = "realtime-session.wav"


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


async def finalize_and_send_stop(
    websocket: WebSocket,
    connection: RealtimeConnection | None,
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
        await finish_sender_task(sender_task, timeout_s=2.0)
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
        await send_error_and_close(websocket, code, error_message)
        return
    except ValueError as exc:
        # An invalid recording that is not a too-short/empty cap — surface it as
        # an invalid recording rather than mislabeling it as a timeout.
        await send_error_and_close(websocket, CODE_REALTIME_AUDIO_INVALID, str(exc))
        return
    except OSError as exc:
        logger.exception("Failed to save realtime session audio.")
        await send_error_and_close(
            websocket,
            CODE_AUDIO_SAVE_FAILED,
            "Failed to save realtime session audio.",
            details={"error": str(exc)},
            close_code=1011,
        )
        return
    except Exception as exc:
        logger.exception("Failed to create realtime analysis job.")
        await send_error_and_close(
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


async def send_control_error_and_close(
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
        await finish_sender_task(sender_task, cancel=True)
    await send_error_and_close(
        websocket,
        code,
        message,
        details=details,
        close_code=close_code,
    )


async def send_error_and_close(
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
