"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Form, UploadFile
from fastapi.responses import JSONResponse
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
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage.enrollments import (
    delete_enrollment,
    list_enrollments,
    sanitize_name,
)
from vocal_analyzer.summaries.metric_registry import (
    build_evidence_status_catalog,
)
from vocal_analyzer.web import analysis_runtime, results_view
from vocal_analyzer.web.docs_registry import METRIC_DOCS
from vocal_analyzer.web.dto.config import AppConfigView, ConfigUpdate
from vocal_analyzer.web.dto.exercises import ExerciseLibraryView
from vocal_analyzer.web.dto.practice import PracticeRecordCreate
from vocal_analyzer.web.dto.preferences import PreferencesPatch
from vocal_analyzer.web.dto.reference import ReferenceList, ReferenceView
from vocal_analyzer.web.errors import (
    CODE_AUDIO_SAVE_FAILED,
    CODE_CONFIG_VALIDATION,
    CODE_INVALID_NAME,
    CODE_NEURAL_UNAVAILABLE,
    CODE_PRACTICE_DELETE_FAILED,
    CODE_PRACTICE_RECORD_NOT_FOUND,
    CODE_PRACTICE_SAVE_FAILED,
    CODE_PREFERENCES_VALIDATION,
    CODE_REFERENCE_EXISTS,
    CODE_REFERENCE_NOT_FOUND,
    CODE_UPLOAD_TOO_LARGE,
    CODE_VALIDATION_FAILED,
    ApiError,
    RaisedApiError,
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
