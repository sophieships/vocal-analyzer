"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import queue
import shutil
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Form, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from starlette.responses import Response

from vocal_analyzer.capabilities import capabilities
from vocal_analyzer.cli.config import UserConfig, load_config, persist_config_update
from vocal_analyzer.cli.enrollment_cmd import (
    EnrollmentModelMissingError,
    NeuralUnavailableError,
    enroll_from_audio,
)
from vocal_analyzer.engine.transcription import SUPPORTED_BACKENDS, SUPPORTED_MODELS
from vocal_analyzer.exercises.library import (
    build_exercise_library,
    build_session_plan,
)
from vocal_analyzer.exercises.targets import derive_exercise_target_profile
from vocal_analyzer.models.profiles import (
    BUILTIN_PROFILES,
    DEFAULT_PROFILE_KEY,
    PITCH_METRIC,
    RESONANCE_METRIC,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage.enrollments import (
    delete_enrollment,
    list_enrollments,
    sanitize_name,
)
from vocal_analyzer.storage.jobs import SESSION_HEADLINE_KEYS, Job
from vocal_analyzer.storage.jobs import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.summaries.metric_registry import (
    build_evidence_status_catalog,
)
from vocal_analyzer.web import analysis_runtime, results_view
from vocal_analyzer.web.docs_registry import METRIC_DOCS
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.config import AppConfigView, ConfigUpdate
from vocal_analyzer.web.dto.exercises import ExerciseLibraryView
from vocal_analyzer.web.dto.practice import PracticeRecordCreate
from vocal_analyzer.web.dto.preferences import PreferencesPatch
from vocal_analyzer.web.dto.reference import ReferenceList, ReferenceView
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_CONFIG_VALIDATION,
    CODE_INVALID_NAME,
    CODE_JOB_NOT_COMPLETE,
    CODE_JOB_NOT_FOUND,
    CODE_JOB_NOT_HELD,
    CODE_JOB_READ_FAILED,
    CODE_NEURAL_UNAVAILABLE,
    CODE_NO_FILE_PROVIDED,
    CODE_PRACTICE_DELETE_FAILED,
    CODE_PRACTICE_RECORD_NOT_FOUND,
    CODE_PRACTICE_SAVE_FAILED,
    CODE_PREFERENCES_VALIDATION,
    CODE_REFERENCE_EXISTS,
    CODE_REFERENCE_NOT_FOUND,
    CODE_SCHEMA_UNSUPPORTED,
    CODE_SESSION_DELETE_FAILED,
    CODE_SESSION_READ_FAILED,
    CODE_UPLOAD_TOO_LARGE,
    CODE_VALIDATION_FAILED,
    ApiError,
    RaisedApiError,
    format_pydantic_message,
)
from vocal_analyzer.web.practice_records import (
    append_practice_record,
    delete_practice_record,
    load_practice_records,
)
from vocal_analyzer.web.preferences import (
    LAYOUT_SURFACES,
    DisplayPrefs,
    LayoutBlock,
    TargetOverride,
    load_preferences,
    persist_preferences_patch,
)
from vocal_analyzer.web.ui_catalog import build_ui_catalog, validate_layout

router = APIRouter()
logger = logging.getLogger(__name__)

_HEADLINE_METRIC_KEYS: Final = SESSION_HEADLINE_KEYS


def _analysis_settings_form(
    pitch_floor: float | None = Form(default=None),
    pitch_ceiling: float | None = Form(default=None),
    formant_mode: str | None = Form(default=None),
    adaptive_pitch: str | None = Form(default=None),
    optimize_formant_ceiling: str | None = Form(default=None),
    model: str | None = Form(default=None),
    backend: str | None = Form(default=None),
    goal_profile: str | None = Form(default=None),
    sibilant_method: str | None = Form(default=None),
    alignment_backend: str | None = Form(default=None),
    alignment_language: str | None = Form(default=None),
    speaker_similarity_method: str | None = Form(default=None),
    speaker_reference: str | None = Form(default=None),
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
        "formant_mode": formant_mode,
        "adaptive_pitch": adaptive_pitch,
        "optimize_formant_ceiling": optimize_formant_ceiling,
        "model": model,
        "backend": backend,
        "goal_profile": goal_profile,
        "sibilant_method": sibilant_method,
        "alignment_backend": alignment_backend,
        "alignment_language": alignment_language,
        "speaker_similarity_method": speaker_similarity_method,
        "speaker_reference": speaker_reference,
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


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/docs-links")
async def get_docs_links() -> JSONResponse:
    """Return the metric-key → absolute ``/docs/...`` URL map.

    The frontend fetches this on dashboard boot so every metric tile
    can render a "Learn more →" link pointing at the right reference
    page. The map is small (~30 entries), static per server boot, and
    safe to cache client-side for a session.
    """
    return JSONResponse({key: f"/docs/{ref}" for key, ref in METRIC_DOCS.items()})


@router.get("/evidence-status")
async def get_evidence_status() -> JSONResponse:
    """Return the acoustic evidence-status catalog used by analysis payloads."""
    return JSONResponse(build_evidence_status_catalog())


@router.get("/exercises", response_model=ExerciseLibraryView)
async def get_exercises() -> ExerciseLibraryView:
    """Return adaptive realtime exercise definitions for the current history."""
    results: list[AnalysisResult] = []
    jobs, _ = analysis_runtime._get_job_store().list(
        kind="analyze",
        status="done",
        limit=100,
        skip_read_errors=True,
    )
    for job in jobs:
        if job.result is None:
            continue
        analysis_payload = job.result.get("analysis")
        if not isinstance(analysis_payload, dict):
            continue
        try:
            results.append(AnalysisResult.from_dict(analysis_payload))
        except (KeyError, TypeError, ValueError):
            logger.warning(
                "Skipping malformed analysis %s while building realtime exercises.",
                job.id,
                exc_info=True,
            )
            continue
    profile = derive_exercise_target_profile(results)
    exercises = build_exercise_library(profile)
    session_plan = build_session_plan(profile, exercises)
    return ExerciseLibraryView.from_domain(
        profile=profile, exercises=exercises, session_plan=session_plan
    )


@router.post("/jobs")
async def upload_audio(
    file: UploadFile,
    settings: Annotated[AnalysisSettings, Depends(_analysis_settings_form)],
) -> JSONResponse:
    """Accept an audio file upload + optional analysis settings.

    Settings come from the dashboard sidebar form as multipart fields
    (via ``_analysis_settings_form``) and flow into ``AnalysisConfig``
    overrides. Omitted fields keep their dataclass defaults so legacy
    clients (and the existing test fixtures) continue to work without
    sending any settings.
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
        plan = analysis_runtime._plan_analysis(settings)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            ),
        ) from exc

    job_id = str(uuid.uuid4())[:8]
    filename = Path(file.filename).name
    store = analysis_runtime._get_job_store()
    audio_path = store.artifact_path(job_id, filename)
    audio_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        upload_too_large = await analysis_runtime._save_bounded_upload(file, audio_path)
    except OSError as exc:
        logger.exception("Failed to write uploaded audio for job %s.", job_id)
        analysis_runtime._safe_unlink(audio_path)
        raise RaisedApiError(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to save uploaded audio.",
                status=500,
            ),
        ) from exc
    finally:
        await file.close()

    if upload_too_large:
        analysis_runtime._safe_unlink(audio_path)
        raise RaisedApiError(
            ApiError(
                code=CODE_UPLOAD_TOO_LARGE,
                message="Upload exceeds 500 MB limit",
                status=413,
            ),
        )

    store.create(
        Job.new(
            id=job_id,
            input=settings.model_dump(mode="json", exclude_none=True),
            audio_path=str(audio_path),
            filename=filename,
        )
    )

    analysis_runtime._submit_analysis(job_id, audio_path, plan)

    return JSONResponse({"job_id": job_id})


def _config_view_response(config: UserConfig) -> JSONResponse:
    """Render the persisted user config + legal values as the /config payload."""
    view = AppConfigView(
        whisper_model=config.whisper_model,
        whisper_backend=config.whisper_backend,
        supported_models=tuple(SUPPORTED_MODELS),
        supported_backends=tuple(SUPPORTED_BACKENDS),
        goal_profile=config.goal_profile,
        show_classification=config.show_classification,
        capabilities=capabilities(),
    )
    return JSONResponse(view.model_dump(mode="json"))


@router.get("/config")
async def get_config() -> JSONResponse:
    """Return the user's persisted preferences and the list of legal values.

    The dashboard reads this on first paint to seed the model selector with
    both the user's saved default and the full set of supported sizes, so
    the dropdown stays in sync with whatever the CLI just wrote.
    """
    return _config_view_response(load_config())


@router.put("/config")
async def update_config(update: ConfigUpdate) -> JSONResponse:
    """Persist user defaults shared by the CLI and dashboard."""
    try:
        config = persist_config_update(
            whisper_model=update.whisper_model,
            whisper_backend=update.whisper_backend,
            goal_profile=update.goal_profile,
            show_classification=update.show_classification,
        )
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_CONFIG_VALIDATION,
                message=str(exc),
                status=422,
            ),
        ) from exc
    return _config_view_response(config)


@router.get("/preferences")
async def get_preferences() -> JSONResponse:
    """Return the user's structured web preferences (the redesign's store).

    Target-band overrides, per-surface layout descriptors, and display prefs.
    The frontend prefs.js store fetches this once on boot and caches it.
    """
    return JSONResponse(load_preferences().to_dict())


@router.patch("/preferences")
async def update_preferences(patch: PreferencesPatch) -> JSONResponse:
    """Apply a partial update to the preferences document.

    Omitted sections are left untouched; a ``target_overrides`` metric mapped
    to ``null`` clears that override. Domain validation (low < high, known
    display vocab) raises 422; layout catalog-legality is validated separately
    (added with the UI catalog).
    """
    try:
        target_overrides: dict[str, TargetOverride | None] | None = None
        if patch.target_overrides is not None:
            target_overrides = {
                metric: (
                    None
                    if dto is None
                    else TargetOverride(low=dto.low, high=dto.high, anchor=dto.anchor)
                )
                for metric, dto in patch.target_overrides.items()
            }

        layout: dict[str, tuple[LayoutBlock, ...]] | None = None
        if patch.layout is not None:
            layout = {
                surface: tuple(
                    LayoutBlock(id=block.id, type=block.type, fields=tuple(block.fields))
                    for block in blocks
                )
                for surface, blocks in patch.layout.items()
            }
            # Catalog-legality gate: unknown/duplicate/over-cap/illegal placement.
            layout_errors = [
                error
                for surface, blocks in layout.items()
                for error in validate_layout(surface, blocks)
            ]
            if layout_errors:
                raise RaisedApiError(
                    ApiError(
                        code=CODE_PREFERENCES_VALIDATION,
                        message="; ".join(layout_errors),
                        status=422,
                    ),
                )

        display = (
            None
            if patch.display is None
            else DisplayPrefs(
                resonance_unit=patch.display.resonance_unit,
                default_timeline_zoom=patch.display.default_timeline_zoom,
            )
        )

        surface_display: dict[str, dict[str, str] | None] | None = None
        if patch.surface_display is not None:
            # Same surface-key gate as layout: the store would tolerantly drop
            # an unknown surface on load, but a PATCH must fail loudly.
            unknown = sorted(set(patch.surface_display) - set(LAYOUT_SURFACES))
            if unknown:
                raise RaisedApiError(
                    ApiError(
                        code=CODE_PREFERENCES_VALIDATION,
                        message=f"Unknown surface_display surface(s): {', '.join(unknown)}.",
                        status=422,
                    ),
                )
            # Per-field: forward only the fields the client actually sent
            # (model_fields_set), so a gender-coding-only patch merges with —
            # never clobbers — a stored feedback_mode, and vice versa. The
            # DTO's Literal types have already validated the values.
            surface_display = {
                surface: (
                    None
                    if dto is None
                    else {
                        field: getattr(dto, field)
                        for field in ("gender_coding", "feedback_mode")
                        if field in dto.model_fields_set
                    }
                )
                for surface, dto in patch.surface_display.items()
            }

        updated = persist_preferences_patch(
            target_overrides=target_overrides,
            layout=layout,
            display=display,
            surface_display=surface_display,
        )
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_PREFERENCES_VALIDATION,
                message=str(exc),
                status=422,
            ),
        ) from exc
    return JSONResponse(updated.to_dict())


@router.get("/practice-records")
async def list_practice_records() -> JSONResponse:
    """List lightweight practice records (newest first) for Home's progress.

    Reads and parses the practice-records file, so the blocking work runs in a
    worker thread to keep the event loop free (same rationale as list_sessions).
    """
    return await asyncio.to_thread(_list_practice_records_sync)


def _list_practice_records_sync() -> JSONResponse:
    """Synchronous body of ``list_practice_records`` (runs off the event loop)."""
    return JSONResponse({"items": [r.to_dict() for r in load_practice_records()]})


@router.post("/practice-records")
async def create_practice_record(record: PracticeRecordCreate) -> JSONResponse:
    """Persist a lightweight practice-session summary (server stamps the time).

    Kept separate from analysis sessions so it stays out of the continuity
    baseline / benchmarks (decision #10).
    """
    try:
        saved = append_practice_record(
            duration_seconds=record.duration_seconds,
            percent_in_target=record.percent_in_target,
            exercise=record.exercise,
            median_pitch_hz=record.median_pitch_hz,
            median_dispersion_hz=record.median_dispersion_hz,
            target_low=record.target_low,
            target_high=record.target_high,
            session_id=record.session_id,
            self_rating=record.self_rating,
            feedback_mode=record.feedback_mode,
            stage_kind=record.stage_kind,
            plan_id=record.plan_id,
            timestamp=datetime.now(UTC).isoformat(),
            record_id=record.record_id,
        )
    except ValueError as exc:
        # Defense in depth: the DTO validates the band before we reach here, but
        # PracticeRecord.__post_init__ enforces the same invariant — keep the two
        # validators from silently diverging into an opaque, miscoded 500.
        raise RaisedApiError(
            ApiError(code=CODE_VALIDATION_FAILED, message=str(exc), status=422),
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
    return JSONResponse(saved.to_dict(), status_code=201)


@router.delete("/practice-records/{record_id}", status_code=204)
async def delete_practice_record_endpoint(record_id: str) -> Response:
    """Remove one practice record from the log.

    Deletes only the lightweight record; a linked full-analysis session is a
    separate resource the client deletes via DELETE /sessions/{id} (Home's
    delete does both when the row is linked).
    """
    try:
        removed = delete_practice_record(record_id)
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


@router.get("/ui/catalog")
async def get_ui_catalog() -> JSONResponse:
    """Enumerate surfaces → legal block types / fields / caps for layout editing.

    The frontend reads this to drive the "Customize" mode (add/swap/reorder) and
    never invents ids; every layout PATCH is validated against the same catalog.
    """
    return JSONResponse(build_ui_catalog())


@router.get("/speaker-references")
async def get_speaker_references() -> JSONResponse:
    """List enrolled speaker references for the analyze form.

    The web UI reads this to populate the optional reference selector.
    Reference enrollment is handled separately from the analyze upload
    flow. An empty list means the selector stays hidden in the UI.
    """
    return await list_references()


@router.get("/references")
async def list_references() -> JSONResponse:
    """List enrolled speaker references."""
    payload = ReferenceList(
        references=tuple(
            ReferenceView.from_enrollment(enrollment) for enrollment in list_enrollments()
        ),
    )
    return JSONResponse(payload.model_dump(mode="json"))


@router.post("/references")
async def create_reference(
    file: UploadFile,
    name: str = Form(...),
) -> JSONResponse:
    """Create a speaker reference enrollment from uploaded audio."""
    try:
        normalized_name = sanitize_name(name)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    if any(enrollment.name == normalized_name for enrollment in list_enrollments()):
        raise RaisedApiError(
            ApiError(
                code=CODE_REFERENCE_EXISTS,
                message=f"Reference {normalized_name!r} already exists.",
                status=409,
            ),
        )

    filename = Path(file.filename or "reference.wav").name
    audio_path = analysis_runtime._upload_dir / f"reference_{uuid.uuid4().hex}_{filename}"
    try:
        upload_too_large = await analysis_runtime._save_bounded_upload(file, audio_path)
    except OSError as exc:
        logger.exception("Failed to save uploaded reference audio.")
        analysis_runtime._safe_unlink(audio_path)
        raise RaisedApiError(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to save uploaded audio.",
                status=500,
            ),
        ) from exc
    finally:
        await file.close()

    if upload_too_large:
        analysis_runtime._safe_unlink(audio_path)
        raise RaisedApiError(
            ApiError(
                code=CODE_UPLOAD_TOO_LARGE,
                message="Upload exceeds 500 MB limit",
                status=413,
            ),
        )

    try:
        enrollment = enroll_from_audio(audio_path, name=normalized_name)
    except NeuralUnavailableError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_NEURAL_UNAVAILABLE,
                message=str(exc),
                status=503,
                details={"install_hint": "uv sync --extra neural"},
            ),
        ) from exc
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    except (EnrollmentModelMissingError, FileNotFoundError) as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_NEURAL_UNAVAILABLE,
                message=str(exc),
                status=503,
                details={"install_hint": "uv sync --extra neural"},
            ),
        ) from exc
    finally:
        analysis_runtime._safe_unlink(audio_path)

    return JSONResponse(
        ReferenceView.from_enrollment(enrollment).model_dump(mode="json"),
        status_code=201,
    )


@router.delete("/references/{name}")
async def delete_reference(name: str) -> Response:
    """Delete a speaker reference enrollment."""
    try:
        normalized_name = sanitize_name(name)
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        ) from exc
    if not delete_enrollment(normalized_name):
        raise RaisedApiError(
            ApiError(
                code=CODE_REFERENCE_NOT_FOUND,
                message="Reference not found",
                status=404,
            ),
        )
    return Response(status_code=204)


@router.get("/profiles")
async def get_profiles() -> JSONResponse:
    """Return metadata for the four built-in voice goal profiles.

    The dashboard uses this to populate a profile selector and to render
    target-band highlighting per profile. Reference profiles share the
    underlying band data (already exposed via the per-result ``ranges``
    payload) — what differs is which band each profile targets.
    """
    profiles = [
        {
            "key": profile.key,
            "display_name": profile.display_name,
            "description": profile.description,
            "target_labels": dict(profile.target_labels),
            "classify_metrics": sorted(profile.classify_metrics),
            # The {low, high} band this profile targets per metric, so the
            # Settings editor can prefill rows and "reset to profile default"
            # without hardcoding the reference ranges. Empty for a
            # tracking-only profile (it targets nothing). Expressiveness is
            # profile-agnostic (no gendered reference range): reference
            # profiles all share the same typical-speech default span.
            "target_bands": {
                **{
                    metric: results_view._target_band(profile, metric)
                    for metric in profile.target_labels
                },
                **(
                    {
                        results_view.EXPRESSIVENESS_METRIC: dict(
                            results_view._EXPRESSIVENESS_DEFAULT_BAND
                        )
                    }
                    if profile.target_labels
                    else {}
                ),
            },
        }
        for profile in BUILTIN_PROFILES.values()
    ]
    return JSONResponse(
        {
            "profiles": profiles,
            "default_profile": DEFAULT_PROFILE_KEY,
        }
    )


@router.get("/jobs/{job_id}")
async def get_job(job_id: str) -> JSONResponse:
    """Return one durable job resource."""
    analysis_runtime._expire_jobs()
    job = analysis_runtime._load_job_record(job_id)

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
    }
    if job.status == "done":
        payload["result"] = job.result
        if job.result:
            payload.update(job.result)
    return JSONResponse(payload)


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: str) -> Response:
    """Stream job progress events to the dashboard via Server-Sent Events."""
    analysis_runtime._expire_jobs()
    analysis_runtime._load_job_record(job_id)

    def _iter_events() -> Iterator[str]:
        subscriber = analysis_runtime._event_bus.subscribe(job_id)
        try:
            latest = analysis_runtime._get_job_store().get(job_id)
            if latest is None:
                yield _format_sse(
                    "error",
                    {"code": CODE_JOB_NOT_FOUND, "message": "Job not found"},
                )
                return
            yield _format_sse("snapshot", analysis_runtime._job_event_payload(latest))
            if latest.status == "done":
                yield _format_sse("done", {"job_id": job_id})
                return
            if latest.status == "error":
                yield _format_sse(
                    "error",
                    {
                        "code": CODE_JOB_NOT_COMPLETE,
                        "message": ((latest.error or {}).get("message") or "Analysis failed"),
                    },
                )
                return

            while True:
                try:
                    event = subscriber.get(timeout=15)
                except queue.Empty:
                    latest = analysis_runtime._get_job_store().get(job_id)
                    if latest is None:
                        yield _format_sse(
                            "error",
                            {"code": CODE_JOB_NOT_FOUND, "message": "Job not found"},
                        )
                        return
                    if latest.status == "done":
                        yield _format_sse("done", {"job_id": job_id})
                        return
                    if latest.status == "error":
                        yield _format_sse(
                            "error",
                            {
                                "code": CODE_JOB_NOT_COMPLETE,
                                "message": (
                                    (latest.error or {}).get("message") or "Analysis failed"
                                ),
                            },
                        )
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
            analysis_runtime._event_bus.unsubscribe(job_id, subscriber)

    return StreamingResponse(_iter_events(), media_type="text/event-stream")


@router.get("/jobs/{job_id}/audio")
async def get_audio(job_id: str) -> Response:
    """Serve the uploaded audio file back for playback."""
    from fastapi.responses import FileResponse

    analysis_runtime._expire_jobs()
    job = analysis_runtime._load_job_record(job_id)
    audio_path = analysis_runtime._require_job_audio(job, message="Audio file not found")

    filename = job.filename or audio_path.name
    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    # Inline, not attachment: Chromium refuses to play <audio> sources served
    # with `Content-Disposition: attachment` — the transport would look wired
    # but never load a duration (UX review F2). Downloads still work via the
    # anchor `download` attribute on same-origin URLs.
    return FileResponse(
        audio_path,
        media_type=media_type,
        filename=filename,
        content_disposition_type="inline",
    )


@router.get("/sessions")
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
            "targets": {
                "pitch": results_view._target_band(profile, PITCH_METRIC),
                "resonance": results_view._target_band(profile, RESONANCE_METRIC),
                "expressiveness": results_view._expressiveness_band(profile),
            },
        }
    )


@router.get("/sessions/{session_id}")
async def get_session(session_id: str) -> JSONResponse:
    """Return one completed analyze job through the session view."""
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


@router.get("/sessions/{session_id}/audio")
async def get_session_audio(session_id: str) -> Response:
    """Serve the persisted audio file for a saved session."""
    return _session_audio_response(session_id)


@router.head("/sessions/{session_id}/audio")
async def head_session_audio(session_id: str) -> Response:
    """Check whether persisted session audio is available for download."""
    return _session_audio_response(session_id)


@router.post("/sessions/{session_id}/jobs")
async def rerun_session(
    session_id: str,
    settings: Annotated[AnalysisSettings, Depends(_analysis_settings_form)],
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


@router.post("/jobs/{job_id}/analyze")
async def analyze_held_job(job_id: str) -> JSONResponse:
    """Submit analysis for a held realtime take — the Save decision.

    The realtime stop already finalized the WAV and stored the analysis
    settings on the held job, so this is a pure go-signal: flip the job to
    queued and hand it to the executor. Discard is the existing
    ``DELETE /sessions/{id}``.
    """
    analysis_runtime._expire_jobs()  # a stale hold should read as deleted here, not flip later
    job = analysis_runtime._load_job_record(job_id)
    if job.kind != "analyze":
        raise analysis_runtime._job_not_found_error()
    if job.status != "held":
        # The status rides in details so the client can tell "already
        # submitted — proceed" (queued/analyzing/done) from anything else.
        raise RaisedApiError(
            ApiError(
                code=CODE_JOB_NOT_HELD,
                message="Job is not held for a save decision.",
                status=409,
                details={"status": job.status},
            ),
        )
    audio_path = analysis_runtime._require_job_audio(job, message="Held audio not found")

    try:
        settings = AnalysisSettings(**job.input)
        plan = analysis_runtime._plan_analysis(settings)
    except (TypeError, ValueError, ValidationError) as exc:
        logger.exception("Held job %s carries unusable analysis settings.", job_id)
        raise RaisedApiError(
            ApiError(
                code=CODE_JOB_READ_FAILED,
                message="Held job settings could not be restored.",
                status=500,
            ),
        ) from exc

    # The transition IS the gate: two concurrent Saves both read `held`
    # above, but only one wins this status-guarded flip — the loser answers
    # from the job's actual state instead of double-submitting the executor.
    transitioned = analysis_runtime._get_job_store().transition(
        job_id,
        from_status="held",
        status="queued",
        phase="queued",
        message="Queued for analysis",
    )
    if transitioned is None:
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
                message="Job is not held for a save decision.",
                status=409,
                details={"status": current.status},
            ),
        )
    analysis_runtime._submit_analysis(job_id, audio_path, plan)
    return JSONResponse({"job_id": job_id}, status_code=202)


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str) -> Response:
    """Remove a saved session job and its persisted artifacts."""
    session = analysis_runtime._load_job_record(session_id, resource="session")
    # Deletable: a saved session (done + labeled) or a held realtime take the
    # user discarded before saving. A held job has no worker touching it, so
    # the delete cannot race an in-flight analysis.
    is_session = session.status == "done" and session.label is not None
    is_held = session.status == "held"
    if session.kind != "analyze" or not (is_session or is_held):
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
