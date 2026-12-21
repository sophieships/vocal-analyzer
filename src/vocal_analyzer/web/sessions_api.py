"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, Form
from fastapi.responses import JSONResponse
from starlette.responses import FileResponse, Response

from vocal_analyzer.config import load_config
from vocal_analyzer.models.edited_transcript import utc_now
from vocal_analyzer.models.session import SESSION_HEADLINE_KEYS
from vocal_analyzer.storage.delete_intent import DeleteIntentError
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.job_rows import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.storage.preferences import locked_preferences
from vocal_analyzer.summaries import presentation
from vocal_analyzer.summaries.passage_vowels import present_vowel_baseline
from vocal_analyzer.web import (
    analysis_runtime,
    job_maintenance,
    job_records,
    jobs_api,
    preferences,
    results_view,
    similarity_trajectory,
    transcript_api,
)
from vocal_analyzer.web.audio_policy import (
    AUDIO_RESPONSE_CONTENT,
    audio_response,
    require_audio_suffix,
)
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.similarity_trajectory import SimilarityTrajectoryView
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_JOB_NOT_COMPLETE,
    CODE_JOB_NOT_HELD,
    CODE_SCHEMA_UNSUPPORTED,
    CODE_SESSION_DELETE_FAILED,
    CODE_SESSION_READ_FAILED,
    CODE_VALIDATION_FAILED,
    WRITE_GUARD_RESPONSES,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
)
from vocal_analyzer.web.preferences_patch import clear_deleted_references

sessions_router = APIRouter()
logger = logging.getLogger(__name__)

_HEADLINE_METRIC_KEYS: Final = SESSION_HEADLINE_KEYS


@sessions_router.get("/targets")
async def get_targets() -> JSONResponse:
    profile = results_view._current_effective_profile()
    return JSONResponse(presentation.present_targets(profile))


@sessions_router.get("/sessions")
async def list_sessions(limit: int = 50, cursor: str | None = None) -> JSONResponse:
    """List saved analysis sessions as a view over completed analyze jobs.

    The listing reads up to 200 session headlines from the job index, opening a
    result file only for a row whose indexed headline is missing. The blocking
    work runs in a worker thread to keep the event loop free for concurrent
    realtime WebSocket/SSE traffic.
    """
    return await asyncio.to_thread(_list_sessions_sync, limit, cursor)


def _list_sessions_sync(limit: int, cursor: str | None) -> JSONResponse:
    """Synchronous body of ``list_sessions`` (runs off the event loop)."""
    job_maintenance.expire_jobs()
    limit = max(1, min(limit, 200))
    store = analysis_runtime._get_job_store()
    try:
        sessions, next_cursor = store.list_session_headlines(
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
                **session.capture,
                "method_versions": presentation.headline_method_versions(
                    session.analysis_method_version
                ),
                "has_audio": store.resolve_audio_path(session.id, session.audio_path) is not None,
                "has_analysis": session.has_analysis,
                "record_id": session.record_id,
            }
        )
    # Current target bands and near margins (resolved profile) so Progress's
    # standing strip, trend chart and band status need no second round trip.
    profile = results_view._current_effective_profile()
    return JSONResponse(
        {
            "items": items,
            "next_cursor": next_cursor,
            # Errored analyses ride alongside the done sessions as an additive
            # sibling array — never mixed into ``items`` — so the client can
            # surface them in a separate "needs attention" group without
            # polluting the saved-session ordering. They carry no
            # headlines (there is no result), just enough to render a quiet row
            # with the failure reason plus retry/delete affordances.
            "errored": _errored_items(cursor, limit),
            **presentation.present_targets(profile),
        }
    )


def _errored_items(cursor: str | None, limit: int) -> list[dict[str, object]]:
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
            # The failure code lets the lists tell a cancelled analysis from a
            # failed one and leave out Try again where a rerun cannot succeed.
            "code": job.error.get("code") if isinstance(job.error, dict) else None,
            "has_audio": _job_has_audio(job),
        }
        for job in jobs
    ]


@sessions_router.get(
    "/sessions/similarity-trajectory",
    response_model=SimilarityTrajectoryView,
    responses={404: {"model": ApiErrorEnvelope}},
)
async def get_similarity_trajectory(
    reference: str = "earliest",
) -> SimilarityTrajectoryView:
    """Compare saved-session embeddings with a self-selected reference.

    Only sidecars made by the current model artifact and preprocessing recipe
    are compared. ``reference=earliest`` uses the oldest of them. Any other
    value selects a user-enrolled speaker reference by name, which must carry
    the same identity. Only cosine scores and descriptive metadata leave the
    server; raw embeddings remain in their private storage sidecars.
    """
    return await asyncio.to_thread(similarity_trajectory.build_similarity_trajectory, reference)


@sessions_router.get("/sessions/{session_id}", responses={404: {"model": ApiErrorEnvelope}})
async def get_session(session_id: str) -> JSONResponse:
    # Intentionally untyped: result is the dynamic analysis blob.
    """Return one completed analyze job through the session view."""
    # Reads and JSON-parses the full result blob and re-derives live metrics, so
    # the blocking work runs off the event loop (same rationale as list_sessions).
    return await asyncio.to_thread(_get_session_sync, session_id)


def _get_session_sync(session_id: str) -> JSONResponse:
    """Synchronous body of ``get_session`` (runs off the event loop)."""
    job = job_records.load_saved_session(session_id)
    store = analysis_runtime._get_job_store()
    edited = transcript_api.stored_edited_transcript(store, job.id)
    result = results_view._result_with_live_metrics(job.result, job.id)
    if result and (reading := result.get("reading_vowels")):
        config = load_config()
        result["vowel_baseline"] = present_vowel_baseline(
            reading,
            job.id,
            job.created_at,
            store.reading_history(),
            config.goal_profile,
            config.goal_set_at,
        )

    return JSONResponse(
        {
            "id": job.id,
            "label": job.label,
            "timestamp": job.created_at,
            "filename": job.filename,
            "result": result,
            "has_audio": _job_has_audio(job),
            "record_id": job.input.get("record_id"),
            "edited_transcript": None if edited is None else edited.to_dict(),
        }
    )


def _job_has_audio(job: Job) -> bool:
    """Whether the job's persisted audio sidecar is still on disk.

    Lets clients render an honest transport (disabled play + "playback
    unavailable") instead of a dead-looking player when a session predates
    audio persistence or its sidecar was removed.
    """
    return analysis_runtime._get_job_store().resolve_audio_path(job.id, job.audio_path) is not None


def _session_audio_response(session_id: str) -> Response:
    """Serve the persisted audio file for a saved session."""
    job = job_records.load_saved_session(session_id)
    audio = job_records.require_job_audio(job, message="Session audio not found")
    return audio_response(job, audio)


@sessions_router.get(
    "/sessions/{session_id}/audio",
    responses={
        404: {"model": ApiErrorEnvelope},
        200: {"content": AUDIO_RESPONSE_CONTENT},
    },
    response_class=FileResponse,
)
async def get_session_audio(session_id: str) -> Response:
    """Serve the persisted audio file for a saved session."""
    return _session_audio_response(session_id)


@sessions_router.head(
    "/sessions/{session_id}/audio",
    responses={
        404: {"model": ApiErrorEnvelope},
        200: {"content": AUDIO_RESPONSE_CONTENT},
    },
    response_class=FileResponse,
)
async def head_session_audio(session_id: str) -> Response:
    """Check whether persisted session audio is available for download."""
    return _session_audio_response(session_id)


@sessions_router.post(
    "/sessions/{session_id}/jobs",
    responses={
        **WRITE_GUARD_RESPONSES,
        404: {"model": ApiErrorEnvelope},
    },
)
async def rerun_session(
    session_id: str,
    settings: Annotated[AnalysisSettings, Depends(jobs_api._analysis_settings_form)],
    transcript_source: Annotated[Literal["whisper", "edited"], Form()] = "whisper",
) -> JSONResponse:
    """Re-run analysis on a stored session's audio with new settings.

    ``transcript_source=edited`` analyses with the session's edited transcript instead of
    running Whisper; 422 when the session has none.
    """
    session = job_records.load_saved_session(session_id)
    saved = (session.result or {}).get("analysis_settings") or {}
    audio_info = (session.result or {}).get("analysis", {}).get("audio_info", {})
    settings = settings.model_copy(
        update={
            "setup_fingerprint": audio_info.get("setup_fingerprint"),
            "passage_id": settings.passage_id or saved.get("passage_id"),
            "passage_text": settings.passage_text or saved.get("passage_text"),
        }
    )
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

    original = (session.result or {}).get("provenance") or {}
    plan = replace(plan, rerun_of=session_id, input_sha256=original.get("input_sha256"))
    # When the re-run took the edited words: the edit's ``consumed_by.at`` once it finishes.
    taken_at: dict[str, str] = {}
    if transcript_source == "edited":
        plan = replace(plan, edited_transcript=transcript_api.rerun_transcript_edit(session_id))
        taken_at["transcript_taken_at"] = utc_now()
    source_audio = job_records.require_job_audio(session, message="Session audio not found")

    job_id = uuid.uuid4().hex
    original_filename = session.filename or source_audio.name
    require_audio_suffix(source_audio)
    require_audio_suffix(original_filename)
    store = analysis_runtime._get_job_store()
    rerun_audio = store.artifact_path(job_id, original_filename)
    job = Job.new(
        id=job_id,
        input={
            **settings.model_dump(mode="json", exclude_none=True),
            "rerun_of": plan.rerun_of,
            "rerun_state": "pending",
            "input_sha256": plan.input_sha256,
            "transcript_source": transcript_source,
            # A job's created_at is its recording's date, so the request is dated here: the
            # newest request of a recording's re-runs is the one it keeps (ADR 0004).
            "requested_at": utc_now(),
            **taken_at,
        },
        audio_path=store.stored_audio_path(rerun_audio),
        filename=original_filename,
        label=session.label,
    )
    await asyncio.to_thread(_stage_rerun, session, job, source_audio, rerun_audio)
    analysis_runtime._submit_analysis(job_id, rerun_audio, plan, expect=(job.status, job.attempt))

    return JSONResponse({"job_id": job_id})


def _stage_rerun(session: Job, job: Job, source_audio: Path, rerun_audio: Path) -> None:
    store = analysis_runtime._get_job_store()
    with locked_preferences(preferences.get_preferences_path()):
        if not store.has_saved_session(session.id):
            raise job_records.session_not_found_error()
        try:
            store.create(replace(job, created_at=session.created_at))
        except (OSError, sqlite3.Error) as exc:
            logger.exception("Failed to persist rerun job for session %s.", session.id)
            raise RaisedApiError(
                ApiError(
                    code=CODE_AUDIO_SAVE_FAILED,
                    message="Failed to create re-analysis job.",
                    status=500,
                )
            ) from exc
        try:
            store.copy_rerun_audio(job.id, source_audio, rerun_audio)
        except OSError as exc:
            logger.exception("Failed to copy session audio for rerun %s.", session.id)
            raise RaisedApiError(
                ApiError(
                    code=CODE_AUDIO_SAVE_FAILED,
                    message="Failed to prepare session audio for re-analysis.",
                    status=500,
                ),
            ) from exc


def _delete_session(session: Job) -> bool:
    with locked_preferences(preferences.get_preferences_path()):
        store = analysis_runtime._get_job_store()
        return store.delete_if_status(session.id, session.status, by_user=True)


@sessions_router.delete(
    "/sessions/{session_id}",
    status_code=204,
    responses={
        204: {"description": "Deleted"},
        **WRITE_GUARD_RESPONSES,
        404: {"model": ApiErrorEnvelope},
        409: {"model": ApiErrorEnvelope},
    },
)
async def delete_session(session_id: str) -> Response:
    """Remove a saved session job and its persisted artifacts."""
    session = job_records.load_job_record(session_id, resource="session")
    # Deletable: a saved session (done + labeled), a held realtime take the
    # user discarded before saving, or an errored analysis. None has a worker
    # writing the job; the delete below is guarded on the status read here, so
    # a Save or retry that queues the job first keeps it.
    is_session = session.status == "done" and session.label is not None
    is_held = session.status == "held"
    is_errored = session.status == "error"
    if session.kind != "analyze" or not (is_session or is_held or is_errored):
        raise job_records.session_not_found_error()

    store = analysis_runtime._get_job_store()
    try:
        deleted = await asyncio.to_thread(_delete_session, session)
    except DeleteIntentError as exc:
        # The delete stopped before its row commit: the session is intact.
        logger.exception(
            "Failed to delete session %s; its delete-intent marker could not be written.",
            session.id,
        )
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_DELETE_FAILED,
                message="Session could not be deleted because its delete-intent "
                "marker could not be written; the session was retained so you "
                "can retry.",
                status=500,
            ),
        ) from exc
    except (OSError, JobSchemaError) as exc:
        logger.exception("Failed to prepare session %s for deletion.", session.id)
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_DELETE_FAILED,
                message="Could not verify related jobs. The recording was retained.",
                status=500,
            ),
        ) from exc
    except sqlite3.Error as exc:
        # Row-first delete: a database failure means nothing was deleted and
        # the session remains fully intact. (A failed artifact rmtree after the
        # row commit is deferred to the orphan sweep, not surfaced here.)
        logger.exception(
            "Failed to delete session %s; its row was retained for retry.",
            session.id,
        )
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_DELETE_FAILED,
                message="Session could not be deleted because the session index "
                "is temporarily unavailable; the session was retained so you can retry.",
                status=500,
            ),
        ) from exc
    if not deleted:
        raise _delete_lost_race_error(store.get(session.id), was_held=is_held)
    if is_session:
        await asyncio.to_thread(clear_deleted_references, store)
    return Response(status_code=204)


def _delete_lost_race_error(current: Job | None, *, was_held: bool) -> RaisedApiError:
    """The reply when a guarded session delete found the job gone or moved on."""
    if current is None:
        return job_records.session_not_found_error()
    return RaisedApiError(
        ApiError(
            code=CODE_JOB_NOT_HELD if was_held else CODE_JOB_NOT_COMPLETE,
            message="Session changed before it could be deleted.",
            status=409,
            details={"status": current.status},
        ),
    )
