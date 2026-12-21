"""Backup export: the installed app's data as a browser-version backup (``.vab``).

The manifest has the rows the browser version writes (``web/app/storage/interchange.ts``):
saved sessions with their reports and recordings, unfinished analyses (``jobs``), the preferences
document, and the settings the browser keeps under these keys: ``app-config`` (the
``/config`` payload), ``speaker-references``, ``speaker-embeddings`` (the vectors of the
exported sessions) and one ``practice-record:<id>`` per practice record, stored with
``session_id`` null as the browser stores it; a session names its practice record in
``recordId`` and carries its edited transcript, when it has one, in ``editedTranscript``.

One backup operation runs at a time. The file is written under the data root's staging folder
and removed when the response ends, whether the download finished or the client went away;
files a crash left there are removed before the next export.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Literal

from fastapi import APIRouter, UploadFile
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from vocal_analyzer import __version__
from vocal_analyzer.config import load_config
from vocal_analyzer.models.profiles import profile_for
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.storage.backup_archive import (
    ARCHIVE_BYTES,
    MAX_ITEMS,
    RESULT_MEDIA_TYPE,
    ArchiveError,
    ArtifactSource,
    discard_staged_archive,
    new_staged_file,
    read_archive,
    staging_directory,
    sweep_staging,
    write_staged_archive,
)
from vocal_analyzer.storage.enrollments import list_enrollments
from vocal_analyzer.storage.job_rows import Job, JobReadError, JobStatus
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.practice_db import PracticeHistoryUnreadableError
from vocal_analyzer.storage.restore_journal import backup_lock
from vocal_analyzer.storage.saved_report import read_report
from vocal_analyzer.storage.session_embeddings import load_session_embedding
from vocal_analyzer.web import analysis_runtime, transcript_api
from vocal_analyzer.web.api import config_view_response, profile_view
from vocal_analyzer.web.audio_policy import AUDIO_MEDIA_TYPES
from vocal_analyzer.web.backup_restore import (
    apply_restore,
    plan_restore,
    summary,
    undo_journal,
)
from vocal_analyzer.web.dto.backup import RestoreSummaryView, RestoreUndoView
from vocal_analyzer.web.dto.practice import PracticeRecordView
from vocal_analyzer.web.errors import (
    CODE_ARCHIVE_DUPLICATE,
    CODE_ARCHIVE_INVALID,
    CODE_BACKUP_BUSY,
    CODE_BACKUP_EXPORT_FAILED,
    CODE_BACKUP_RESTORE_FAILED,
    CODE_PRACTICE_HISTORY_UNREADABLE,
    CODE_RESTORE_UNDO_UNAVAILABLE,
    CODE_UPLOAD_TOO_LARGE,
    TOO_LARGE_RESPONSES,
    WRITE_GUARD_RESPONSES,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
)
from vocal_analyzer.web.jobs_api import JOB_CONTEXT_KEYS
from vocal_analyzer.web.practice_records import load_practice_records
from vocal_analyzer.web.preferences import load_preferences
from vocal_analyzer.web.restore_recovery import recover_stopped_restore
from vocal_analyzer.web.thread_work import finish_on_cancel
from vocal_analyzer.web.uploads import safe_unlink, save_bounded_upload

backup_router = APIRouter()
logger = logging.getLogger(__name__)

BACKUP_MEDIA_TYPE = "application/vnd.vocal-analyzer.backup"
PRACTICE_RECORD_PREFIX = "practice-record:"
EMBEDDINGS_KEY = "speaker-embeddings"
REFERENCES_KEY = "speaker-references"
_PAGE = 200
_CHUNK = 1024 * 1024
_UNFINISHED: tuple[JobStatus, ...] = ("held", "queued", "analyzing", "transcribing", "error")


def _all_jobs(store: JobStore, **filters: Any) -> list[Job]:
    jobs: list[Job] = []
    cursor: str | None = None
    while True:
        page, cursor = store.list(kind="analyze", limit=_PAGE, cursor=cursor, **filters)
        jobs.extend(page)
        if cursor is None:
            return jobs


def _error(job: Job) -> dict[str, str] | None:
    if not isinstance(job.error, dict):
        return None
    return {
        "code": str(job.error.get("code") or "ANALYSIS_FAILED"),
        "message": str(job.error.get("message") or "Analysis failed."),
    }


def _job_row(
    job: Job, recording: tuple[str, str], config: dict[str, Any], preferences: dict[str, object]
) -> dict[str, Any]:
    """An unfinished analysis as the browser keeps it: the job and what a retry analyzes with."""
    settings = {k: v for k, v in job.input.items() if k not in JOB_CONTEXT_KEYS}
    job_input: dict[str, Any] = {"settings": settings}
    if record_id := job.input.get("record_id"):
        job_input["record_id"] = record_id
    if job.input.get("rerun_of") and job.input.get("transcript_source") in ("edited", "whisper"):
        job_input["transcript_source"] = job.input["transcript_source"]
    profile = profile_view(profile_for(settings.get("goal_profile") or config["goal_profile"]))
    hashes = {k: job.input[k] for k in ("input_sha256", "rerun_of") if k in job.input}
    return {
        "job": {
            "id": job.id,
            "kind": "analyze",
            "status": job.status,
            "phase": job.phase,
            "created_at": job.created_at,
            "updated_at": job.updated_at,
            "timestamp": job.created_at,
            "filename": job.filename,
            "label": job.label,
            "input": job_input,
            "error": _error(job),
        },
        **({"requested_at": job.input["requested_at"]} if "requested_at" in job.input else {}),
        "audioId": recording[0],
        "audioType": recording[1],
        "sessionId": job.id,
        "provenance": {
            "settings": settings,
            "config": config,
            "profile": {**profile.model_dump(mode="json"), "preferences": preferences},
            "runtime": {"id": "installed", "version": __version__},
            "models": [],
            **hashes,
        },
    }


def _backup_contents(store: JobStore) -> tuple[dict[str, Any], list[ArtifactSource]]:
    config = config_view_response(load_config()).model_dump(mode="json")
    preferences = load_preferences().to_dict()
    artifacts: list[ArtifactSource] = []

    def recording(job: Job) -> tuple[str, str] | None:
        audio = store.resolve_audio_path(job.id, job.audio_path)
        if audio is None:
            return None
        media_type = AUDIO_MEDIA_TYPES.get(audio.suffix.lower(), "")
        artifacts.append(ArtifactSource(f"recording-{len(artifacts) + 1}", audio, media_type))
        return artifacts[-1].id, media_type

    sessions: list[dict[str, Any]] = []
    embeddings: list[dict[str, Any]] = []
    for job in _all_jobs(store, status="done", label_set=True):
        audio = recording(job)
        record_id = job.input.get("record_id")
        edited = transcript_api.stored_edited_transcript(store, job.id)
        # A session saved without an analysis (as some moved from the old history file were)
        # has no report to carry, so its row names none.
        result_id = None
        if job.result is not None:
            report = read_report(job.result)[0]
            result = json.dumps(report, allow_nan=False, separators=(",", ":")).encode()
            result_id = f"result-{len(sessions) + 1}"
            artifacts.append(ArtifactSource(result_id, result, RESULT_MEDIA_TYPE))
        sessions.append(
            {
                "session": {
                    "id": job.id,
                    "label": job.label,
                    "filename": job.filename,
                    "timestamp": job.created_at,
                    "has_audio": audio is not None,
                },
                "resultId": result_id,
                "audioId": audio[0] if audio else None,
                "audioType": audio[1] if audio else None,
                "models": [],
                **({"recordId": record_id} if record_id else {}),
                **({"editedTranscript": edited.to_dict()} if edited else {}),
            }
        )
        try:
            vector = load_session_embedding(store.session_embedding_path(job.id))
        except FileNotFoundError:
            continue
        except ValueError:
            logger.warning("Leaving the unreadable speaker vector of %s out of the backup.", job.id)
            continue
        embeddings.append(
            {
                "session_id": job.id,
                "label": job.label,
                "timestamp": job.created_at,
                "speaker": vector.to_dict(),
            }
        )
    jobs: list[dict[str, Any]] = []
    for status in _UNFINISHED:
        for job in _all_jobs(store, status=status):
            if (audio := recording(job)) is not None:
                jobs.append(_job_row(job, audio, config, preferences))
    if len(sessions) + len(jobs) > MAX_ITEMS:
        raise ArchiveError("A backup holds at most 10,000 recordings.")
    references = [
        {
            "name": item.name,
            "created_at": item.created_at,
            "source_sha256": item.source_sha256,
            "speaker": {
                "schema_version": 1 if item.artifact_sha256 is None else 2,
                "embedding": list(item.embedding),
                "model_name": item.embedding_model_name,
                "model_version": item.embedding_model_version,
                **(
                    {}
                    if item.artifact_sha256 is None
                    else {
                        "artifact_sha256": item.artifact_sha256,
                        "preprocessing_id": item.preprocessing_id,
                    }
                ),
            },
        }
        for item in list_enrollments()
    ]
    settings: list[dict[str, Any]] = [{"key": "app-config", "value": config}]
    if references:
        settings.append({"key": REFERENCES_KEY, "value": references})
    if embeddings:
        settings.append({"key": EMBEDDINGS_KEY, "value": embeddings})
    settings.extend(
        {
            "key": PRACTICE_RECORD_PREFIX + record.id,
            "value": PracticeRecordView.from_domain(record, None).model_dump(mode="json"),
        }
        for record in load_practice_records()
    )
    rows = {
        "sessions": sessions,
        **({"jobs": jobs} if jobs else {}),
        "preferences": preferences,
        "settings": settings,
    }
    return rows, artifacts


def _export_backup() -> Path:
    store = analysis_runtime._get_job_store()
    staging = staging_directory(store.root)
    try:
        sweep_staging(staging)
        return write_staged_archive(*_backup_contents(store), staging)
    except PracticeHistoryUnreadableError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_PRACTICE_HISTORY_UNREADABLE, message=str(exc), status=503),
        ) from exc
    except ArchiveError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_ARCHIVE_INVALID, message=str(exc), status=422)
        ) from exc
    except (JobReadError, OSError) as exc:
        logger.exception("Backup export failed.")
        raise RaisedApiError(
            ApiError(
                code=CODE_BACKUP_EXPORT_FAILED,
                message="The backup could not be written: a saved recording could not be read.",
                status=500,
            ),
        ) from exc


def acquire_backup_lock() -> None:
    """Take ``backup_lock`` or answer 409 while another export or restore runs."""
    if not backup_lock.acquire(blocking=False):
        raise RaisedApiError(
            ApiError(
                code=CODE_BACKUP_BUSY,
                message="Another backup or restore is running. Try again when it finishes.",
                status=409,
            )
        )


async def _chunks(handle: IO[bytes]) -> AsyncIterator[bytes]:
    while chunk := await finish_on_cancel(asyncio.to_thread(handle.read, _CHUNK)):
        yield chunk


class _StagedFileResponse(StreamingResponse):
    """Streams a staged backup file, then closes and removes it and runs ``finish``. The
    cleanup wraps the whole send, so it runs when the client disconnects mid-download, which
    a background task does not."""

    def __init__(self, path: Path, filename: str, finish: Callable[[], None]) -> None:
        size = path.stat().st_size
        self._path = path
        self._handle = path.open("rb")
        self._finish = finish
        super().__init__(
            _chunks(self._handle),
            media_type=BACKUP_MEDIA_TYPE,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Length": str(size),
            },
        )

    def _close_and_discard(self) -> None:
        try:
            self._handle.close()
        finally:
            discard_staged_archive(self._path)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                await finish_on_cancel(asyncio.to_thread(self._close_and_discard))
            finally:
                self._finish()


def _prepare_export() -> _StagedFileResponse:
    path = _export_backup()
    try:
        return _StagedFileResponse(
            path,
            f"vocal-analyzer-backup-{datetime.now(UTC).date().isoformat()}.vab",
            backup_lock.release,
        )
    except BaseException:
        discard_staged_archive(path)
        raise


@backup_router.get(
    "/backup",
    response_class=StreamingResponse,
    responses={200: {"content": {BACKUP_MEDIA_TYPE: {}}}, 409: {"model": ApiErrorEnvelope}},
)
async def export_backup() -> StreamingResponse:
    """Download the saved sessions, the unfinished analyses whose audio is still present,
    the preferences and the settings a restore can apply as one ``.vab`` file that the
    installed app and the browser version both restore. Answers 409
    ``backup_busy`` while another export or restore runs."""
    acquire_backup_lock()
    response = None
    try:
        response = await finish_on_cancel(
            asyncio.to_thread(_prepare_export), discard=_StagedFileResponse._close_and_discard
        )
        return response
    finally:
        if response is None:
            backup_lock.release()


def _api_error(code: str, message: str, status: int) -> RaisedApiError:
    return RaisedApiError(ApiError(code=code, message=message, status=status))


def _restore(path: Path, dry_run: bool, duplicates: str) -> dict[str, Any]:
    store = analysis_runtime._get_job_store()
    try:
        archive = read_archive(path)
        if not dry_run:
            recover_stopped_restore(store)
        plan = plan_restore(archive, store)
        if duplicates == "refuse" and any(plan.skipped.values()):
            raise _api_error(
                CODE_ARCHIVE_DUPLICATE,
                "Some of this backup is already here, and duplicates=refuse was asked for. "
                "Nothing was changed.",
                409,
            )
        if not dry_run:
            apply_restore(plan, store)
        return summary(plan, dry_run=dry_run)
    except ArchiveError as exc:
        raise _api_error(exc.code, str(exc), 422) from exc
    except PracticeHistoryUnreadableError as exc:
        raise _api_error(CODE_PRACTICE_HISTORY_UNREADABLE, str(exc), 503) from exc
    except (OSError, sqlite3.Error, ValueError) as exc:
        logger.exception("Backup restore failed.")
        raise _api_error(
            CODE_BACKUP_RESTORE_FAILED,
            "The restore could not finish; what it had added was removed and your settings "
            "were put back.",
            500,
        ) from exc


def _prepare_restore() -> Path:
    staging = staging_directory(analysis_runtime._get_job_store().root)
    sweep_staging(staging)
    return new_staged_file(staging)


@backup_router.post(
    "/backup/restore",
    response_model=RestoreSummaryView,
    responses={
        400: {"model": ApiErrorEnvelope},
        **WRITE_GUARD_RESPONSES,
        409: {"model": ApiErrorEnvelope},
        **TOO_LARGE_RESPONSES,
    },
)
async def restore_backup(
    file: UploadFile, dry_run: bool = False, duplicates: Literal["skip", "refuse"] = "skip"
) -> dict[str, Any]:
    """Restore a ``.vab`` backup from either build. It adds the sessions, unfinished
    analyses, practice records and speaker references this app does not have, skips the
    ones it has, the ones deleted here and speaker references saved without a model
    identity, and replaces the preference sections the backup holds and the goal,
    show_classification and analysis settings.
    ``dry_run`` reports the same without changing anything. A backup from a newer version
    is refused with 422 ``archive_version_unsupported``, an invalid one with 422
    ``archive_invalid``; either way nothing changes."""
    acquire_backup_lock()
    try:
        path = await finish_on_cancel(asyncio.to_thread(_prepare_restore), discard=safe_unlink)
        try:
            if await save_bounded_upload(file, path, limit=ARCHIVE_BYTES):
                raise _api_error(CODE_UPLOAD_TOO_LARGE, "A backup is at most 2 GiB.", 413)
            return await finish_on_cancel(asyncio.to_thread(_restore, path, dry_run, duplicates))
        finally:
            await finish_on_cancel(asyncio.to_thread(discard_staged_archive, path))
    finally:
        backup_lock.release()


def _undo() -> dict[str, Any]:
    store = analysis_runtime._get_job_store()
    try:
        journal = restore_journal.read_journal(store.root)
        if journal is None:
            raise _api_error(CODE_RESTORE_UNDO_UNAVAILABLE, "There is no restore to undo.", 404)
        if journal.undo_expired(restore_journal.clock()):
            restore_journal.clear_journal(store.root)
            raise _api_error(
                CODE_RESTORE_UNDO_UNAVAILABLE,
                "This restore is kept and can no longer be undone.",
                409,
            )
        return undo_journal(journal, store)
    except PracticeHistoryUnreadableError as exc:
        raise _api_error(CODE_PRACTICE_HISTORY_UNREADABLE, str(exc), 503) from exc
    except (OSError, sqlite3.Error, ValueError) as exc:
        logger.exception("Undoing the backup restore failed.")
        raise _api_error(
            CODE_BACKUP_RESTORE_FAILED, "The restore could not be undone. Try again.", 500
        ) from exc


@backup_router.post(
    "/backup/restore/undo",
    response_model=RestoreUndoView,
    responses={
        **WRITE_GUARD_RESPONSES,
        404: {"model": ApiErrorEnvelope},
        409: {"model": ApiErrorEnvelope},
    },
)
def undo_restore() -> dict[str, Any]:
    """Undo the last restore: remove what it added and put preferences and settings back
    as they were. A preference section or setting changed since the restore is kept, and its
    name from the restore's ``replaced`` is listed in ``kept``.
    404 ``restore_undo_unavailable`` when there is nothing to undo, and 409
    ``restore_undo_unavailable`` more than 60 s after the restore, which keeps it."""
    acquire_backup_lock()
    try:
        return _undo()
    finally:
        backup_lock.release()
