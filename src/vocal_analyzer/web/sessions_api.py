"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Annotated, Final

import numpy as np
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from starlette.responses import Response

from vocal_analyzer.engine.neural.speaker_similarity import cosine_similarity
from vocal_analyzer.models.profiles import (
    PITCH_METRIC,
    RESONANCE_METRIC,
)
from vocal_analyzer.storage.enrollments import (
    EnrollmentNotFoundError,
    load_enrollment,
    sanitize_name,
)
from vocal_analyzer.storage.jobs import SESSION_HEADLINE_KEYS, Job, SessionHeadline
from vocal_analyzer.storage.jobs import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, load_session_embedding
from vocal_analyzer.web import analysis_runtime, jobs_api, results_view
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.similarity_trajectory import (
    SimilarityTrajectoryPointView,
    SimilarityTrajectoryReferenceView,
    SimilarityTrajectoryView,
)
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_INVALID_NAME,
    CODE_REFERENCE_NOT_FOUND,
    CODE_SCHEMA_UNSUPPORTED,
    CODE_SESSION_DELETE_FAILED,
    CODE_SESSION_READ_FAILED,
    CODE_VALIDATION_FAILED,
    ApiError,
    RaisedApiError,
)

sessions_router = APIRouter()
logger = logging.getLogger(__name__)

_HEADLINE_METRIC_KEYS: Final = SESSION_HEADLINE_KEYS


@sessions_router.get("/targets")
async def get_targets() -> JSONResponse:
    profile = results_view._current_effective_profile()
    return JSONResponse({"targets": {
        "pitch": results_view._target_band(profile, PITCH_METRIC),
        "resonance": results_view._target_band(profile, RESONANCE_METRIC),
        "expressiveness": results_view._expressiveness_band(profile),
    }, "target_directions": dict(profile.target_directions)})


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
            "target_directions": dict(profile.target_directions),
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


@sessions_router.get(
    "/sessions/similarity-trajectory",
    response_model=SimilarityTrajectoryView,
)
async def get_similarity_trajectory(
    reference: str = "earliest",
) -> SimilarityTrajectoryView:
    """Compare saved-session embeddings with a self-selected reference.

    ``reference=earliest`` uses the oldest saved session that has a compatible
    private embedding. Any other value selects a user-enrolled speaker
    reference by name. Only cosine scores and descriptive metadata leave the
    server; raw embeddings remain in their private storage sidecars.
    """
    return await asyncio.to_thread(_similarity_trajectory_sync, reference)


def _load_trajectory_sessions() -> list[SessionHeadline]:
    """Load saved-session headlines in chronological order."""
    sessions: list[SessionHeadline] = []
    cursor: str | None = None
    try:
        while True:
            page, next_cursor = analysis_runtime._get_job_store().list_session_headlines(
                kind="analyze",
                status="done",
                label_set=True,
                limit=500,
                cursor=cursor,
                skip_read_errors=True,
            )
            sessions.extend(page)
            if next_cursor is None:
                break
            cursor = next_cursor
    except (JobSchemaError, ValueError, OSError) as exc:
        logger.exception("Failed to list sessions for similarity trajectory.")
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to load the similarity trajectory.",
                status=500,
            ),
        ) from exc
    return list(reversed(sessions))


def _read_session_embeddings(
    sessions: list[SessionHeadline],
) -> tuple[list[tuple[SessionHeadline, SessionEmbedding]], int]:
    """Read valid private sidecars, counting absent or malformed entries."""
    store = analysis_runtime._get_job_store()
    available: list[tuple[SessionHeadline, SessionEmbedding]] = []
    unavailable = 0
    for session in sessions:
        try:
            embedding = load_session_embedding(store.session_embedding_path(session.id))
        except FileNotFoundError:
            unavailable += 1
            continue
        except (OSError, TypeError, ValueError):
            unavailable += 1
            logger.warning(
                "Skipping unreadable session embedding for %s.",
                session.id,
                exc_info=True,
            )
            continue
        available.append((session, embedding))
    return available, unavailable


def _named_trajectory_reference(
    name: str,
) -> tuple[np.ndarray, SimilarityTrajectoryReferenceView]:
    try:
        normalized_name = sanitize_name(name)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    try:
        enrollment = load_enrollment(normalized_name)
    except EnrollmentNotFoundError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_REFERENCE_NOT_FOUND,
                message="Reference not found",
                status=404,
            ),
        ) from exc
    except (OSError, TypeError, ValueError, KeyError) as exc:
        logger.exception("Failed to load speaker reference %s.", normalized_name)
        raise RaisedApiError(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to load the similarity trajectory.",
                status=500,
            ),
        ) from exc
    return (
        np.asarray(enrollment.embedding, dtype=np.float64),
        SimilarityTrajectoryReferenceView(
            kind="speaker_reference",
            id=enrollment.name,
            label=enrollment.name,
            created_at=enrollment.created_at,
            embedding_model_name=enrollment.embedding_model_name,
            embedding_model_version=enrollment.embedding_model_version,
        ),
    )


def _earliest_current_model_reference(
    available: list[tuple[SessionHeadline, SessionEmbedding]],
) -> tuple[np.ndarray, SimilarityTrajectoryReferenceView] | None:
    """Choose the earliest usable vector in the newest usable model cohort.

    A pinned model upgrade must not let one obsolete historical sidecar hide a
    long, mutually compatible run of newer sessions. The newest sidecar
    defines the active model cohort; the cohort's earliest session is the
    self-reference anchor. Every entry in ``available`` is usable by
    construction: SessionEmbedding validates finite, non-zero-norm vectors,
    and malformed sidecars were already counted unavailable at read time.
    """
    if not available:
        return None
    active_model_embedding = available[-1][1]
    active_model = (active_model_embedding.model_name, active_model_embedding.model_version)
    for session, embedding in available:
        if (embedding.model_name, embedding.model_version) != active_model:
            continue
        return (
            np.asarray(embedding.embedding, dtype=np.float64),
            SimilarityTrajectoryReferenceView(
                kind="earliest_session",
                id=session.id,
                label=session.label or session.filename or "Earliest session",
                created_at=session.created_at,
                embedding_model_name=embedding.model_name,
                embedding_model_version=embedding.model_version,
            ),
        )
    return None


def _similarity_trajectory_sync(reference: str) -> SimilarityTrajectoryView:
    sessions = _load_trajectory_sessions()
    available, unavailable = _read_session_embeddings(sessions)

    selected = (
        _earliest_current_model_reference(available)
        if reference == "earliest"
        else _named_trajectory_reference(reference)
    )
    if selected is None:
        return SimilarityTrajectoryView(
            reference=None,
            points=(),
            unavailable_session_count=unavailable + len(available),
        )
    reference_vector, reference_view = selected

    points: list[SimilarityTrajectoryPointView] = []
    for session, embedding in available:
        if (
            embedding.model_name != reference_view.embedding_model_name
            or embedding.model_version != reference_view.embedding_model_version
        ):
            unavailable += 1
            continue
        try:
            score = cosine_similarity(
                reference_vector,
                np.asarray(embedding.embedding, dtype=np.float64),
            )
        except ValueError:
            unavailable += 1
            logger.warning(
                "Skipping incompatible session embedding for %s.",
                session.id,
                exc_info=True,
            )
            continue
        points.append(
            SimilarityTrajectoryPointView(
                session_id=session.id,
                label=session.label or session.filename or "Saved session",
                timestamp=session.created_at,
                similarity=score,
            )
        )

    return SimilarityTrajectoryView(
        reference=reference_view,
        points=tuple(points),
        unavailable_session_count=unavailable,
    )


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
    is_session = session.status == "done" and session.label is not None
    is_held = session.status == "held"
    is_errored = session.status == "error"
    if session.kind != "analyze" or not (is_session or is_held or is_errored):
        raise analysis_runtime._session_not_found_error()

    try:
        analysis_runtime._get_job_store().delete(session.id)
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
    return Response(status_code=204)
