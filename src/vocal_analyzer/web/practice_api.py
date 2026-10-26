"""Practice-record endpoints: the lightweight log of takes behind Home's progress."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from fastapi import APIRouter
from starlette.responses import Response

from vocal_analyzer.exercises.take_context import TakeContext
from vocal_analyzer.realtime.resonance import LIVE_RESONANCE_ESTIMATOR
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.dto.practice import (
    PracticeRecordCreate,
    PracticeRecordList,
    PracticeRecordView,
)
from vocal_analyzer.web.errors import (
    CODE_PRACTICE_DELETE_FAILED,
    CODE_PRACTICE_HISTORY_UNREADABLE,
    CODE_PRACTICE_RECORD_CONFLICT,
    CODE_PRACTICE_RECORD_DELETED,
    CODE_PRACTICE_RECORD_NOT_FOUND,
    CODE_PRACTICE_SAVE_FAILED,
    CODE_VALIDATION_FAILED,
    ApiError,
    RaisedApiError,
)
from vocal_analyzer.web.practice_records import (
    PracticeHistoryUnreadableError,
    PracticeRecordConflictError,
    PracticeRecordDeletedError,
    append_practice_record,
    delete_practice_record,
    deleted_practice_record_ids,
    load_practice_records,
)

practice_router = APIRouter()
logger = logging.getLogger(__name__)


@practice_router.get("/practice-records", response_model=PracticeRecordList)
async def list_practice_records() -> PracticeRecordList:
    """List lightweight practice records (newest first) for Home's progress, and
    the ids of deleted records. An unreadable deletion history
    (``practice_deleted_ids.json``) answers 503.

    Reads and parses the practice-records file, so the blocking work runs in a
    worker thread to keep the event loop free (same rationale as list_sessions).
    """
    return await asyncio.to_thread(_list_practice_records_sync)


def _list_practice_records_sync() -> PracticeRecordList:
    """Synchronous body of ``list_practice_records`` (runs off the event loop)."""
    try:
        deleted_ids = tuple(deleted_practice_record_ids())
    except PracticeHistoryUnreadableError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_PRACTICE_HISTORY_UNREADABLE, message=str(exc), status=503),
        ) from exc
    return PracticeRecordList(
        items=tuple(PracticeRecordView.from_domain(r) for r in load_practice_records()),
        deleted_ids=deleted_ids,
    )


@practice_router.post("/practice-records", response_model=PracticeRecordView, status_code=201)
async def create_practice_record(
    record: PracticeRecordCreate, response: Response
) -> PracticeRecordView:
    """Persist a lightweight practice-session summary (server stamps the time).

    Kept separate from analysis sessions so it stays out of the continuity
    baseline / benchmarks (decision #10). A ``record_id`` already stored
    answers 200 with the stored row when the body matches it and 409
    ``practice_record_conflict`` when it does not. A ``record_id`` that was
    deleted answers 409 ``practice_record_deleted`` and writes nothing. An
    unreadable deletion history (``practice_deleted_ids.json``) answers 503
    ``practice_history_unreadable``.
    """
    timestamp = datetime.now(UTC).isoformat()
    try:
        saved, created = await asyncio.to_thread(
            append_practice_record,
            duration_seconds=record.duration_seconds,
            percent_in_target=record.percent_in_target,
            exercise=record.exercise,
            exercise_id=record.exercise_id,
            exercise_adherence=record.exercise_adherence,
            dispersion_estimator=(
                None if record.median_dispersion_hz is None else LIVE_RESONANCE_ESTIMATOR
            ),
            median_pitch_hz=record.median_pitch_hz,
            median_dispersion_hz=record.median_dispersion_hz,
            target_low=record.target_low,
            target_high=record.target_high,
            session_id=record.session_id,
            self_rating=record.self_rating,
            feedback_mode=record.feedback_mode,
            stage_kind=record.stage_kind,
            plan_id=record.plan_id,
            error_unit=record.error_unit,
            median_offset=record.median_offset,
            offset_iqr=record.offset_iqr,
            scored_seconds=record.scored_seconds,
            phrase_text=record.phrase_text,
            chain_vowel=record.chain_vowel,
            chain_index=record.chain_index,
            chain_step=record.chain_step,
            segment_scores=(
                None
                if record.segment_scores is None
                else tuple(row.model_dump() for row in record.segment_scores)
            ),
            context=(
                None
                if record.context is None
                else TakeContext.from_dict(record.context.model_dump())
            ),
            timestamp=timestamp,
            record_id=record.record_id,
            get_job=analysis_runtime._get_job_store().get,
        )
    except PracticeHistoryUnreadableError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_PRACTICE_HISTORY_UNREADABLE, message=str(exc), status=503),
        ) from exc
    except PracticeRecordDeletedError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_PRACTICE_RECORD_DELETED, message=str(exc), status=409),
        ) from exc
    except ValueError as exc:
        # Defense in depth: the DTO validates the band before we reach here, but
        # PracticeRecord.__post_init__ enforces the same invariant — keep the two
        # validators from silently diverging into an opaque, miscoded 500.
        raise RaisedApiError(
            ApiError(code=CODE_VALIDATION_FAILED, message=str(exc), status=422),
        ) from exc
    except PracticeRecordConflictError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_PRACTICE_RECORD_CONFLICT,
                message=f"Practice record {exc.record_id} already holds a different take.",
                status=409,
            ),
        ) from exc
    except OSError as exc:
        logger.error("Failed to persist practice record: %s", exc)
        raise RaisedApiError(
            ApiError(
                code=CODE_PRACTICE_SAVE_FAILED,
                message="Could not save the practice record.",
                status=500,
            ),
        ) from exc
    if not created:
        response.status_code = 200
    return PracticeRecordView.from_domain(saved)


@practice_router.delete("/practice-records/{record_id}", status_code=204)
async def delete_practice_record_endpoint(record_id: str) -> Response:
    """Remove one practice record from the log.

    Deletes only the lightweight record; a linked full-analysis session is a
    separate resource the client deletes via DELETE /sessions/{id} (Home's
    delete does both when the row is linked). The id is added to the deletion
    history so a later create for it answers 409 ``practice_record_deleted``.
    An unreadable deletion history (``practice_deleted_ids.json``) answers 503
    ``practice_history_unreadable`` for every id.
    """
    try:
        removed = delete_practice_record(record_id)
    except PracticeHistoryUnreadableError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_PRACTICE_HISTORY_UNREADABLE, message=str(exc), status=503),
        ) from exc
    except OSError as exc:
        # Same contract as the POST sibling: disk trouble is a structured,
        # logged 500 — not a bare framework traceback.
        logger.error("Failed to delete practice record %s: %s", record_id, exc)
        raise RaisedApiError(
            ApiError(
                code=CODE_PRACTICE_DELETE_FAILED,
                message="Could not delete the practice record.",
                status=500,
            ),
        ) from exc
    if not removed:
        raise RaisedApiError(
            ApiError(
                code=CODE_PRACTICE_RECORD_NOT_FOUND,
                message="Practice record not found",
                status=404,
            ),
        )
    return Response(status_code=204)
