"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import shutil
import uuid
from pathlib import Path
from typing import Annotated, Final

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from starlette.responses import Response

from vocal_analyzer.models.profiles import (
    PITCH_METRIC,
    RESONANCE_METRIC,
)
from vocal_analyzer.storage.jobs import SESSION_HEADLINE_KEYS, Job
from vocal_analyzer.storage.jobs import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.web import analysis_runtime, jobs_api, results_view
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_SCHEMA_UNSUPPORTED,
    CODE_SESSION_DELETE_FAILED,
    CODE_SESSION_READ_FAILED,
    CODE_VALIDATION_FAILED,
    ApiError,
    RaisedApiError,
)

router = APIRouter()
logger = logging.getLogger(__name__)

sessions_router = APIRouter()
logger = logging.getLogger(__name__)

_HEADLINE_METRIC_KEYS: Final = SESSION_HEADLINE_KEYS


@sessions_router.get("/sessions")
async def list_sessions(limit: int = 50, cursor: str | None = None) -> JSONResponse:
    """List saved analysis sessions as a view over completed analyze jobs.

    The listing reads and full-parses ~2 JSON files per session for up to 200
    sessions, so the blocking work runs in a worker thread to keep the event
    loop free for concurrent realtime WebSocket/SSE traffic.
    """
    return await asyncio.to_thread(_list_sessions_sync, limit, cursor)


def _list_sessions_sync(limit: int, cursor: str | None) -> JSONResponse:
    """Synchronous body of ``list_sessions`` (runs off the event loop)."""
    analysis_runtime._expire_jobs()
    limit = max(1, min(limit, 200))
    try:
        sessions, next_cursor = analysis_runtime._get_job_store().list_session_headlines(
            kind="analyze",
            status="done",
            label_set=True,
            limit=limit,
            cursor=cursor,
            # One corrupt or unsupported-schema blob (only legacy, not-yet-
            # backfilled rows even hit the blob) must not 500/422 the whole
            # session list — skip-and-warn, matching the jobs listing and the
            # watchdog scan. Backfilled rows never read a blob here at all.
            skip_read_errors=True,
        )
    except JobSchemaError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message=(
                    "Saved sessions use an unsupported storage format. Run vocal-analyzer migrate."
                ),
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        ) from exc
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        logger.exception("Failed to load saved sessions from JobStore.")
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to load saved sessions.",
                status=500,
            ),
        ) from exc
    items = []
    for session in sessions:
        items.append(
            {
                "id": session.id,
                "label": session.label,
                "timestamp": session.created_at,
                "filename": session.filename,
                "duration_seconds": session.duration_seconds,
                "headlines": session.headlines,
                "has_audio": _audio_path_exists(session.audio_path),
            }
        )
    # Current target bands (resolved profile) so Home's standing strip + trend
    # chart can shade the band without a second round trip. Cheap to compute.
    profile = results_view._current_effective_profile()
    return JSONResponse(
        {
            "items": items,
            "next_cursor": next_cursor,
            # Errored analyses ride alongside the done sessions as an additive
            # sibling array — never mixed into ``items`` — so the client can
            # surface them in a separate "needs attention" group without
            # polluting the saved-session ordering (#348). They carry no
            # headlines (there is no result), just enough to render a quiet row
            # with the failure reason plus retry/delete affordances.
            "errored": _errored_items(cursor, limit),
            "targets": {
                "pitch": results_view._target_band(profile, PITCH_METRIC),
                "resonance": results_view._target_band(profile, RESONANCE_METRIC),
                "expressiveness": results_view._expressiveness_band(profile),
            },
        }
    )


def _errored_items(cursor: str | None, limit: int) -> list[dict]:
    """List errored analyze jobs for the library's needs-attention group.

    Only the first page carries the errored group (there is no separate errored
    cursor — a paginated scroll through saved sessions must not re-list the
    failures on every page). Errored jobs have no result blob, so ``list``
    reads only their tiny job.json; one unreadable row is skipped, not fatal.
    """
    if cursor:
        return []
    jobs, _ = analysis_runtime._get_job_store().list(
        kind="analyze",
        status="error",
        limit=limit,
        skip_read_errors=True,
    )
    return [
        {
            "id": job.id,
            "label": job.label,
            "timestamp": job.created_at,
            "filename": job.filename,
            # job.error comes off disk untyped (Job.from_dict passes it
            # through), so one hand-edited/corrupt blob whose error isn't a
            # dict must degrade to the generic message here — never 500 the
            # whole library listing.
            "error": (job.error.get("message") if isinstance(job.error, dict) else None)
            or "Analysis failed.",
            "has_audio": _job_has_audio(job),
        }
        for job in jobs
    ]


@sessions_router.get("/sessions/{session_id}")
async def get_session(session_id: str) -> JSONResponse:
    # Intentionally untyped in #398: result is the dynamic analysis blob.
    """Return one completed analyze job through the session view."""
    # Reads and JSON-parses the full result blob and re-derives live metrics, so
    # the blocking work runs off the event loop (same rationale as list_sessions).
    return await asyncio.to_thread(_get_session_sync, session_id)


def _get_session_sync(session_id: str) -> JSONResponse:
    """Synchronous body of ``get_session`` (runs off the event loop)."""
    job = analysis_runtime._load_saved_session(session_id)

    return JSONResponse(
        {
            "id": job.id,
            "label": job.label,
            "timestamp": job.created_at,
            "filename": job.filename,
            "result": results_view._result_with_live_metrics(job.result, job.id),
            "has_audio": _job_has_audio(job),
        }
    )


def _audio_path_exists(audio_path: str | None) -> bool:
    """Whether a persisted audio sidecar path is still a readable file on disk."""
    if not audio_path:
        return False
    try:
        return Path(audio_path).exists()
    except OSError:
        return False


def _job_has_audio(job: Job) -> bool:
    """Whether the job's persisted audio sidecar is still on disk.

    Lets clients render an honest transport (disabled play + "playback
    unavailable") instead of a dead-looking player when a session predates
    audio persistence or its sidecar was removed.
    """
    return _audio_path_exists(job.audio_path)


def _session_audio_response(session_id: str) -> Response:
    """Serve the persisted audio file for a saved session."""
    from fastapi.responses import FileResponse

    job = analysis_runtime._load_saved_session(session_id)
    audio = analysis_runtime._require_job_audio(job, message="Session audio not found")

    filename = job.filename or audio.name
    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    # Inline so browsers will actually play it (see get_audio above).
    return FileResponse(
        audio,
        media_type=media_type,
        filename=filename,
        content_disposition_type="inline",
    )


@sessions_router.get("/sessions/{session_id}/audio")
async def get_session_audio(session_id: str) -> Response:
    """Serve the persisted audio file for a saved session."""
    return _session_audio_response(session_id)


@sessions_router.head("/sessions/{session_id}/audio")
async def head_session_audio(session_id: str) -> Response:
    """Check whether persisted session audio is available for download."""
    return _session_audio_response(session_id)


@sessions_router.post("/sessions/{session_id}/jobs")
async def rerun_session(
    session_id: str,
    settings: Annotated[AnalysisSettings, Depends(jobs_api._analysis_settings_form)],
) -> JSONResponse:
    """Re-run analysis on a stored session's audio with new settings."""
    try:
        plan = analysis_runtime._plan_analysis(settings)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            ),
        ) from exc

    session = analysis_runtime._load_saved_session(session_id)
    source_audio = analysis_runtime._require_job_audio(session, message="Session audio not found")

    job_id = str(uuid.uuid4())[:8]
    original_filename = session.filename or source_audio.name
    store = analysis_runtime._get_job_store()
    rerun_audio = store.artifact_path(job_id, original_filename)
    rerun_audio.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(source_audio, rerun_audio)
    except OSError as exc:
        logger.exception("Failed to copy session audio for rerun %s.", session_id)
        raise RaisedApiError(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to prepare session audio for re-analysis.",
                status=500,
            ),
        ) from exc

    try:
        store.create(
            Job.new(
                id=job_id,
                input=settings.model_dump(mode="json", exclude_none=True),
                audio_path=str(rerun_audio),
                filename=original_filename,
            )
        )
    except Exception as exc:
        analysis_runtime._safe_unlink(rerun_audio)
        logger.exception("Failed to persist rerun job for session %s.", session_id)
        raise RaisedApiError(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to create re-analysis job.",
                status=500,
            ),
        ) from exc

    analysis_runtime._submit_analysis(job_id, rerun_audio, plan)

    return JSONResponse({"job_id": job_id})


@sessions_router.delete("/sessions/{session_id}")
async def delete_session(session_id: str) -> Response:
    """Remove a saved session job and its persisted artifacts."""
    session = analysis_runtime._load_job_record(session_id, resource="session")
    # Deletable: a saved session (done + labeled), a held realtime take the
    # user discarded before saving, or an errored analysis. Held and errored
    # are terminal-for-deletion states with no worker writing the job, so the
    # delete cannot race an in-flight analysis. (A concurrent retry can flip an
    # errored job back to queued; that races the user's own two actions and the
    # worker degrades cleanly if its dir vanishes, so it needs no extra guard.)
    # Erroring jobs used to strand their directories forever with no delete path
    # (#342).
    is_session = session.status == "done" and session.label is not None
    is_held = session.status == "held"
    is_errored = session.status == "error"
    if session.kind != "analyze" or not (is_session or is_held or is_errored):
        raise analysis_runtime._session_not_found_error()

    try:
        analysis_runtime._get_job_store().delete(session.id)
    except OSError as exc:
        logger.exception(
            "Removed job row for %s but failed to remove session artifacts.",
            session.id,
        )
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_DELETE_FAILED,
                message="Session record removed but on-disk artifacts "
                "could not be cleaned; manual cleanup may be needed.",
                status=500,
            ),
        ) from exc
    return Response(status_code=204)
