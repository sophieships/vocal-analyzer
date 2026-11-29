"""Durable job rows for the API routes: lookup, saved sessions and audio, as API errors."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Literal

from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.job_rows import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.dto.jobs import ActiveJobList, ActiveJobView
from vocal_analyzer.web.errors import (
    CODE_AUDIO_NOT_FOUND,
    CODE_JOB_NOT_FOUND,
    CODE_JOB_READ_FAILED,
    CODE_SCHEMA_UNSUPPORTED,
    CODE_SESSION_NOT_FOUND,
    CODE_SESSION_READ_FAILED,
    ApiError,
    RaisedApiError,
)

logger = logging.getLogger(__name__)


def list_active_jobs() -> ActiveJobList:
    store = analysis_runtime._get_job_store()
    items = []
    for row in store.list_active(kind="analyze"):
        if row.status == "held":
            continue
        job = store.get(row.id)
        if job is None or job.status not in {"queued", "transcribing", "analyzing"}:
            continue
        progress = analysis_runtime._job_event_payload(job)
        items.append(
            ActiveJobView(
                id=job.id,
                name=job.label or job.filename or job.id,
                phase=progress["phase"],
                fraction=progress["fraction"],
                session_id=job.id,
            )
        )
    return ActiveJobList(items=tuple(items))


def _schema_unsupported_error(exc: JobSchemaError, *, resource: str) -> RaisedApiError:
    """A stored row uses a schema this build cannot read → structured 422."""
    return RaisedApiError(
        ApiError(
            code=CODE_SCHEMA_UNSUPPORTED,
            message=(
                f"This {resource} uses an unsupported storage format. Run vocal-analyzer migrate."
            ),
            status=422,
            details={"found": exc.found, "expected": exc.expected},
        )
    )


def job_not_found_error() -> RaisedApiError:
    return RaisedApiError(
        ApiError(code=CODE_JOB_NOT_FOUND, message="Job not found", status=404),
    )


def session_not_found_error() -> RaisedApiError:
    return RaisedApiError(
        ApiError(code=CODE_SESSION_NOT_FOUND, message="Session not found", status=404),
    )


def load_job_record(job_id: str, *, resource: Literal["job", "session"] = "job") -> Job:
    """Read one durable job row, mapping every storage failure to the envelope.

    ``resource`` picks the job/session wording: the schema-unsupported
    message, the read-failure code, and the 404 code. Single-sourcing the
    guard keeps the routes that need a row wire-identical instead of each
    hand-rolling (and drifting on) the same three failure branches.
    """
    is_session = resource == "session"
    try:
        job = analysis_runtime._get_job_store().get(job_id)
    except JobSchemaError as exc:
        raise _schema_unsupported_error(exc, resource=resource) from exc
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        logger.exception("Failed to read %s %s.", resource, job_id)
        if is_session:
            raise RaisedApiError(
                ApiError(
                    code=CODE_SESSION_READ_FAILED,
                    message="Failed to read session data.",
                    status=500,
                )
            ) from exc
        raise RaisedApiError(
            ApiError(
                code=CODE_JOB_READ_FAILED,
                message="Failed to read job data.",
                status=500,
            )
        ) from exc
    if job is None:
        raise session_not_found_error() if is_session else job_not_found_error()
    return job


def load_saved_session(session_id: str) -> Job:
    """Load a saved session: a completed, labeled analyze job."""
    job = load_job_record(session_id, resource="session")
    if job.kind != "analyze" or job.status != "done" or job.label is None:
        raise session_not_found_error()
    return job


def require_job_audio(job: Job, *, message: str) -> Path:
    """Return the job's persisted audio file, or a structured 404."""
    audio_path = analysis_runtime._get_job_store().resolve_audio_path(job.id, job.audio_path)
    if audio_path is None:
        raise RaisedApiError(
            ApiError(code=CODE_AUDIO_NOT_FOUND, message=message, status=404),
        )
    return audio_path
