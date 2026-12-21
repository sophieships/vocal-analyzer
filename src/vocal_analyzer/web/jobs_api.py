"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Form, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from starlette.requests import ClientDisconnect
from starlette.responses import FileResponse, Response

from vocal_analyzer.models.edited_transcript import utc_now
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web import (
    analysis_runtime,
    job_maintenance,
    job_records,
    transcript_api,
    uploads,
)
from vocal_analyzer.web.audio_policy import (
    AUDIO_RESPONSE_CONTENT,
    audio_response,
    require_audio_suffix,
)
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.jobs import ActiveJobList
from vocal_analyzer.web.dto.take_context import RecordId
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_JOB_NOT_COMPLETE,
    CODE_JOB_NOT_FOUND,
    CODE_JOB_NOT_HELD,
    CODE_JOB_READ_FAILED,
    CODE_NO_FILE_PROVIDED,
    CODE_UPLOAD_TOO_LARGE,
    CODE_VALIDATION_FAILED,
    TOO_LARGE_RESPONSES,
    WRITE_GUARD_RESPONSES,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
    format_pydantic_message,
)
from vocal_analyzer.web.events import JobEvent, JobEventStream
from vocal_analyzer.web.realtime_start import take_label
from vocal_analyzer.web.rerun_completion import restored_retry
from vocal_analyzer.web.thread_work import finish_on_cancel

jobs_router = APIRouter()
logger = logging.getLogger(__name__)


def _analysis_settings_form(
    pitch_floor: float | None = Form(default=None),
    pitch_ceiling: float | None = Form(default=None),
    max_formant_hz: float | None = Form(default=None),
    preprocess: str | None = Form(default=None),
    formant_mode: str | None = Form(default=None),
    adaptive_pitch: str | None = Form(default=None),
    optimize_formant_ceiling: str | None = Form(default=None),
    model: str | None = Form(default=None),
    backend: str | None = Form(default=None),
    goal_profile: str | None = Form(default=None),
    sibilant_method: str | None = Form(default=None),
    passage_id: str | None = Form(default=None),
    passage_text: str | None = Form(default=None),
    alignment_backend: str | None = Form(default=None),
    alignment_language: str | None = Form(default=None),
    speaker_similarity_method: str | None = Form(default=None),
    speaker_reference: str | None = Form(default=None),
    setup_fingerprint: str | None = Form(default=None),
) -> AnalysisSettings:
    """FastAPI dependency: the dashboard sidebar form, declared once.

    Both multipart analyze routes (``POST /jobs`` and
    ``POST /sessions/{id}/jobs``) accept the same optional sidebar
    fields; this dependency is their single declaration, so the two
    routes cannot drift.

    The values come straight off the HTML form as raw strings;
    AnalysisSettings' ``mode="before"`` field validators coerce them
    (e.g. "true" -> bool, the model/backend aliases -> whisper_*
    fields). ``model_validate`` is the type-clean entry point for that
    loosely-typed input. Invalid values become the structured
    ``CODE_VALIDATION_FAILED`` envelope without leaking pydantic
    internals into the wire format.
    """
    raw: dict[str, object | None] = {
        "pitch_floor": pitch_floor,
        "pitch_ceiling": pitch_ceiling,
        "max_formant_hz": max_formant_hz,
        "preprocess": preprocess,
        "formant_mode": formant_mode,
        "adaptive_pitch": adaptive_pitch,
        "optimize_formant_ceiling": optimize_formant_ceiling,
        "model": model,
        "backend": backend,
        "goal_profile": goal_profile,
        "sibilant_method": sibilant_method,
        "passage_text": passage_text,
        "passage_id": passage_id,
        "alignment_backend": alignment_backend,
        "alignment_language": alignment_language,
        "speaker_similarity_method": speaker_similarity_method,
        "speaker_reference": speaker_reference,
        "setup_fingerprint": setup_fingerprint,
    }
    try:
        return AnalysisSettings.model_validate(raw)
    except ValidationError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=format_pydantic_message(exc.errors()),
                status=422,
            )
        ) from exc


@jobs_router.post(
    "/jobs",
    responses={
        **WRITE_GUARD_RESPONSES,
        **TOO_LARGE_RESPONSES,
    },
)
async def upload_audio(
    request: Request,
    file: UploadFile,
    settings: Annotated[AnalysisSettings, Depends(_analysis_settings_form)],
    record_id: Annotated[RecordId | None, Form()] = None,
    label: Annotated[str | None, Form()] = None,
    mode: Annotated[Literal["hold", "analyze"], Form()] = "analyze",
) -> Response:
    """Accept an audio file upload + optional analysis settings.

    Settings come as multipart fields (via ``_analysis_settings_form``); the
    bundled UI sends the resolved settings from ``GET /config``. They flow
    into ``AnalysisConfig`` overrides. An omitted acoustic setting uses the
    engine default; an omitted goal profile, Whisper model or backend uses
    the saved one.
    """
    if not file.filename:
        raise RaisedApiError(
            ApiError(
                code=CODE_NO_FILE_PROVIDED,
                message="No file provided",
                status=400,
            ),
        )

    try:
        plan = await asyncio.to_thread(analysis_runtime._plan_analysis, settings)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            ),
        ) from exc

    job_id = uuid.uuid4().hex
    filename = Path(file.filename).name
    await asyncio.to_thread(require_audio_suffix, filename)
    store = await asyncio.to_thread(analysis_runtime._get_job_store)
    audio_path: Path | None = None

    def create_upload_job() -> Job:
        nonlocal audio_path
        path = store.artifact_path(job_id, filename)
        created = store.create(
            Job.new(
                id=job_id,
                input=settings.model_dump(mode="json", exclude_none=True),
                audio_path=store.stored_audio_path(path),
                filename=filename,
            )
        )
        audio_path = path
        return created

    staged = False
    try:
        try:
            created = await finish_on_cancel(asyncio.to_thread(create_upload_job))
        except Exception as exc:
            logger.exception("Failed to persist upload job %s.", job_id)
            raise RaisedApiError(
                ApiError(
                    code=CODE_AUDIO_SAVE_FAILED,
                    message="Failed to create analysis job.",
                    status=500,
                ),
            ) from exc
        assert audio_path is not None
        if await uploads.stage_job_upload(request, file, audio_path):
            raise RaisedApiError(
                ApiError(
                    code=CODE_UPLOAD_TOO_LARGE,
                    message="Upload exceeds 500 MB limit",
                    status=413,
                ),
            )
        staged = True
    except ClientDisconnect:
        return Response(status_code=204)
    except OSError as exc:
        logger.exception("Failed to write uploaded audio for job %s.", job_id)
        raise RaisedApiError(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to save uploaded audio.",
                status=500,
            ),
        ) from exc
    finally:
        if not staged and audio_path is not None:
            await finish_on_cancel(asyncio.to_thread(store.delete, job_id))

    label = take_label(label)
    if record_id or label or mode == "hold":
        try:
            accepted = await finish_on_cancel(
                asyncio.to_thread(
                    analysis_runtime.submit_analysis_job_from_audio,
                    audio_path,
                    filename=filename,
                    settings=settings,
                    hold=mode == "hold",
                    label=label,
                    record_id=record_id,
                )
            )
        finally:
            await finish_on_cancel(asyncio.to_thread(store.delete, job_id))
        job_id = accepted
    else:
        await finish_on_cancel(
            asyncio.to_thread(
                analysis_runtime._submit_analysis,
                job_id,
                audio_path,
                plan,
                expect=(created.status, created.attempt),
            )
        )

    return JSONResponse({"job_id": job_id})


@jobs_router.get("/jobs")
def list_jobs(status: Literal["active"] = "active") -> ActiveJobList:
    """List queued and running analyses available to follow."""
    job_maintenance.expire_jobs()
    return job_records.list_active_jobs()


@jobs_router.get("/jobs/{job_id}", responses={404: {"model": ApiErrorEnvelope}})
def get_job(job_id: str) -> JSONResponse:
    """Return one durable job resource."""
    job_maintenance.expire_jobs()
    return _get_job_response(job_id)


def _get_job_response(job_id: str) -> JSONResponse:
    job = job_records.load_job_record(job_id)

    payload: dict[str, Any] = {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "phase": job.phase,
        "progress": job.message,
        "filename": job.filename,
        "label": job.label,
        "timestamp": job.created_at,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "input": job.input,
        "error": job.error,
        "speaker_vector_error": job.speaker_vector_error,
    }
    if job.status == "done":
        # The result blob rides under a single "result" key. It was previously
        # ALSO merged into the top level (payload.update(job.result)), doubling a
        # multi-MB response and letting result keys shadow envelope fields
        # (status/error/label). Frontend consumers read data.result, so the merge
        # is dropped: the envelope always wins and the blob is sent once.
        #
        # Intentional: this serves the AT-ANALYSIS-TIME payload verbatim
        # (metrics, evidence_status, and summary as computed when the job ran).
        # Unlike GET /sessions/{id}, in-flight job views are NOT rebuilt through
        # the live profile — they show the just-produced result of THIS run, so
        # a later preference change must not retro-edit it here. Saved
        # sessions get the read-time refresh (results_view._result_with_live_metrics).
        payload["result"] = job.result
    return JSONResponse(payload)


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@jobs_router.get(
    "/jobs/{job_id}/events",
    responses={
        404: {"model": ApiErrorEnvelope},
        200: {"content": {"text/event-stream": {}}},
    },
    response_class=StreamingResponse,
)
async def job_events(job_id: str) -> Response:
    # SSE and file responses are transports rather than JSON response models.
    """Stream job progress events to the dashboard via Server-Sent Events."""
    await asyncio.to_thread(_require_event_job, job_id)
    event_bus = analysis_runtime.job_event_bus()

    async def _iter_events() -> AsyncGenerator[str, None]:
        subscriber = event_bus.subscribe(job_id)
        try:
            store = await asyncio.to_thread(analysis_runtime._get_job_store)
            latest = await asyncio.to_thread(store.get, job_id)
            if latest is not None:
                yield _format_sse("snapshot", analysis_runtime._job_event_payload(latest))
            terminal = _terminal_job_event(job_id, latest)
            if terminal is not None:
                yield _format_sse(terminal.type, terminal.data)
                return

            while True:
                try:
                    async with asyncio.timeout(15):
                        event = await subscriber.get()
                except TimeoutError:
                    latest = await asyncio.to_thread(store.get, job_id)
                    terminal = _terminal_job_event(job_id, latest)
                    if terminal is not None:
                        yield _format_sse(terminal.type, terminal.data)
                        return
                    yield ": keepalive\n\n"
                    continue
                yield _format_sse(event.type, event.data)
                if event.type in {"done", "error"}:
                    return
        except Exception:
            logger.exception("Job event stream failed for %s.", job_id)
            yield _format_sse(
                "error",
                {
                    "code": CODE_JOB_NOT_COMPLETE,
                    "message": "Job event stream failed.",
                },
            )
        finally:
            event_bus.unsubscribe(job_id, subscriber)

    return JobEventStream(_iter_events())


def _require_event_job(job_id: str) -> None:
    job_maintenance.expire_jobs()
    job_records.load_job_record(job_id)


def _terminal_job_event(job_id: str, job: Job | None) -> JobEvent | None:
    if job is None:
        return JobEvent("error", {"code": CODE_JOB_NOT_FOUND, "message": "Job not found"})
    if job.status == "done":
        return JobEvent("done", {"job_id": job_id})
    if job.status == "error":
        return JobEvent(
            "error",
            {
                "code": CODE_JOB_NOT_COMPLETE,
                "message": (job.error or {}).get("message") or "Analysis failed",
            },
        )
    return None


@jobs_router.get(
    "/jobs/{job_id}/audio",
    responses={
        404: {"model": ApiErrorEnvelope},
        200: {"content": AUDIO_RESPONSE_CONTENT},
    },
    response_class=FileResponse,
)
def get_audio(job_id: str) -> Response:
    """Serve the uploaded audio file back for playback."""
    job_maintenance.expire_jobs()
    job = job_records.load_job_record(job_id)
    audio_path = job_records.require_job_audio(job, message="Audio file not found")
    return audio_response(job, audio_path)


_SUBMITTABLE_STATUSES: frozenset[str] = frozenset({"held", "error"})

#: Practice and rerun ownership travel separately from analysis settings (ADR 0004).
JOB_CONTEXT_KEYS: frozenset[str] = frozenset(
    {
        "record_id",
        "rerun_of",
        "rerun_sha256",
        "rerun_state",
        "replaced_source",
        "input_sha256",
        "transcript_source",
        "transcript_taken_at",
        "requested_at",
    }
)


@jobs_router.post(
    "/jobs/{job_id}/analyze",
    status_code=202,
    responses={
        202: {
            "description": "Analysis submitted",
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "properties": {"job_id": {"type": "string"}},
                        "required": ["job_id"],
                    }
                }
            },
        },
        **WRITE_GUARD_RESPONSES,
        404: {"model": ApiErrorEnvelope},
        409: {"model": ApiErrorEnvelope},
    },
)
def analyze_held_job(job_id: str) -> JSONResponse:
    """Submit analysis for a held realtime take or retry an errored analysis.

    The realtime stop (for a held take) or the prior failed run (for an errored
    job) already finalized the WAV and stored the analysis settings. This
    checks the audio is present, rebuilds the analysis plan from the stored
    settings (an edited-transcript rerun reads the current edit again) and
    queues a new attempt.
    Discard/remove is the existing ``DELETE /sessions/{id}``.
    """
    job_maintenance.expire_jobs()  # a stale hold should read as deleted here, not flip later
    job = job_records.load_job_record(job_id)
    if job.kind != "analyze":
        raise job_records.job_not_found_error()
    if job.status not in _SUBMITTABLE_STATUSES:
        # The status rides in details so the client can tell "already
        # submitted — proceed" (queued/analyzing/done) from anything else.
        raise RaisedApiError(
            ApiError(
                code=CODE_JOB_NOT_HELD,
                message="Job is not awaiting analysis submission.",
                status=409,
                details={"status": job.status},
            ),
        )
    audio_path = job_records.require_job_audio(
        job,
        # A retry whose audio was already pruned (retention sweep, manual
        # cleanup) must fail cleanly here, not 500 later in the worker.
        message="Audio not found" if job.status == "error" else "Held audio not found",
    )

    require_audio_suffix(audio_path)

    edit_source = job.input.get("rerun_of")
    if "rerun_sha256" in job.input:
        job, edit_source = restored_retry(analysis_runtime._get_job_store(), job)

    try:
        settings = AnalysisSettings(
            **{key: value for key, value in job.input.items() if key not in JOB_CONTEXT_KEYS}
        )
        plan = analysis_runtime._plan_analysis(settings)
        if "rerun_of" in job.input:
            plan = replace(
                plan, rerun_of=job.input["rerun_of"], input_sha256=job.input["input_sha256"]
            )
        retried_input = job.input
        if edit_source and job.input.get("transcript_source") == "edited":
            # The source session keeps its edited transcript until a rerun completes, and
            # the retry takes its words again now.
            plan = replace(
                plan,
                edited_transcript=transcript_api.rerun_transcript_edit(edit_source),
            )
            retried_input = {**job.input, "transcript_taken_at": utc_now()}
    except (TypeError, ValueError, ValidationError) as exc:
        logger.exception("Job %s carries unusable analysis settings.", job_id)
        raise RaisedApiError(
            ApiError(
                code=CODE_JOB_READ_FAILED,
                message="Job settings could not be restored.",
                status=500,
            ),
        ) from exc

    # The status-and-attempt check IS the gate: two concurrent Saves/retries both read the
    # same submittable job above, but only one queues it under a new attempt; the loser
    # answers from the job's actual state instead of double-submitting the executor. The
    # prior failure is cleared, so a retried job carries no stale error once it re-queues.
    submitted = analysis_runtime._submit_analysis(
        job_id,
        audio_path,
        plan,
        expect=(job.status, job.attempt),
        message="Queued for analysis",
        input=retried_input,
    )
    if submitted is None:
        current = analysis_runtime._get_job_store().get(job_id)
        if current is None:
            raise RaisedApiError(
                ApiError(
                    code=CODE_JOB_NOT_FOUND,
                    message="Job not found",
                    status=404,
                ),
            )
        raise RaisedApiError(
            ApiError(
                code=CODE_JOB_NOT_HELD,
                message="Job is not awaiting analysis submission.",
                status=409,
                details={"status": current.status},
            ),
        )
    return JSONResponse({"job_id": job_id}, status_code=202)
