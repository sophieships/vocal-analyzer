"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from vocal_analyzer.capabilities import capabilities
from vocal_analyzer.config import UserConfig, load_config, persist_config_update
from vocal_analyzer.engine.transcription import SUPPORTED_BACKENDS, SUPPORTED_MODELS
from vocal_analyzer.exercises.library import present_exercise_library
from vocal_analyzer.exercises.targets import MAX_PITCH_TARGET_HZ, MIN_PITCH_TARGET_HZ
from vocal_analyzer.models.profiles import (
    BUILTIN_PROFILES,
    UNCHOSEN_PROFILE_KEY,
    VoiceGoalProfile,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.pipeline import analysis_settings_payload
from vocal_analyzer.summaries import presentation
from vocal_analyzer.summaries.metric_registry import (
    build_evidence_status_catalog,
)
from vocal_analyzer.web import analysis_runtime, results_view
from vocal_analyzer.web.docs_registry import METRIC_DOCS, docs_href
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.config import AppConfigView, ConfigUpdate
from vocal_analyzer.web.dto.exercises import ExerciseLibraryView
from vocal_analyzer.web.dto.preferences import PreferencesPatch
from vocal_analyzer.web.dto.profile import ProfilesView, ProfileView, TargetBandView
from vocal_analyzer.web.errors import (
    CODE_CONFIG_VALIDATION,
    CODE_PREFERENCES_CONFLICT,
    CODE_PREFERENCES_SAVE_FAILED,
    CODE_PREFERENCES_VALIDATION,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
)
from vocal_analyzer.web.layout_types import LAYOUT_SURFACES, LayoutBlock
from vocal_analyzer.web.preferences import (
    PreferencesConflictError,
    TargetOverride,
    load_preferences,
    preferences_etag,
)
from vocal_analyzer.web.preferences_patch import SURFACE_DISPLAY_FIELDS, persist_preferences_patch
from vocal_analyzer.web.ui_catalog import build_ui_catalog, validate_layout

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health")
async def health(request: Request) -> dict[str, str | bool]:
    return {
        "status": "ok",
        "shared_secret_enabled": getattr(request.app.state, "shared_secret", None) is not None,
    }


@router.get("/auth")
async def auth_status(request: Request) -> JSONResponse:
    """Report whether this server requires the shared-secret access key.

    The bundled UI reads this on boot to decide whether to prompt for (and
    attach) the key on write requests. It deliberately reveals only *whether*
    a key is required, never the key itself — the client supplies the secret
    it was configured with. On a default localhost server this returns
    ``{"required": false}`` and the UI attaches nothing.
    """
    secret = getattr(request.app.state, "shared_secret", None)
    return JSONResponse({"required": secret is not None})


@router.post(
    "/auth/check", responses={401: {"model": ApiErrorEnvelope}, 403: {"model": ApiErrorEnvelope}}
)
async def auth_check() -> JSONResponse:
    """Authenticated no-op for verifying a stored access key.

    A POST under ``/api/``, so the shared-secret middleware guards it exactly
    like a real write: the Settings surface fires one request here after the
    user pastes a key and reads the status — 200 means the key works, 401/403
    means it does not. A dedicated no-op is used instead of an "idempotent"
    write like ``PATCH /preferences {}`` because that still takes the
    preferences file lock and rewrites the file; this route has zero side
    effects by construction. With no secret configured it returns 200 for
    anything, which is the honest answer ("this server accepts your writes").
    """
    return JSONResponse({"ok": True})


# Intentionally untyped response maps in #398: docs-links, evidence-status,
# and ui/catalog have dynamic keys and would require RootModel plus nested DTOs
# that duplicate their builders. Preferences are also intentionally untyped:
# their serializers conditionally omit None and empty values, which a plain
# response model cannot preserve. See the route-local note below.
@router.get("/docs-links")
async def get_docs_links() -> JSONResponse:
    """Return the metric-key → absolute ``/docs/...`` URL map.

    The frontend fetches this on dashboard boot so every metric tile
    can render a "Learn more →" link pointing at the right reference
    page. The map is small (~30 entries), static per server boot, and
    safe to cache client-side for a session.
    """
    return JSONResponse({key: docs_href(key) for key in METRIC_DOCS})


@router.get("/evidence-status")
async def get_evidence_status() -> JSONResponse:
    """Return the acoustic evidence-status catalog used by analysis payloads."""
    return JSONResponse(build_evidence_status_catalog())


@router.get("/exercises", response_model=ExerciseLibraryView)
async def get_exercises() -> ExerciseLibraryView:
    """Return adaptive realtime exercise definitions for the current history.

    Building the library reads and parses up to 100 full result blobs to derive the adaptive
    target profile, so the blocking work runs in a worker thread to keep the event loop free
    (same rationale as list_sessions). While the history, the goal and the saved anchor are
    unchanged, the last library is served without that work.
    """
    return await asyncio.to_thread(_get_exercises_sync)


# The newest saved analyses the exercise library derives its targets from.
_EXERCISE_HISTORY_LIMIT = 100
# The last library served and what it was built from. Practice asks for the library each time it
# opens, and a minute of speech saves a result blob of about 2 MB.
_exercise_library: tuple[tuple[object, ...], ExerciseLibraryView] | None = None


def _get_exercises_sync() -> ExerciseLibraryView:
    """Synchronous body of ``get_exercises`` (runs off the event loop)."""
    global _exercise_library
    store = analysis_runtime._get_job_store()
    pitch = load_preferences().target_overrides.get("pitch")
    profile = results_view._current_effective_profile()
    built_from = (
        store.root,
        store.done_analysis_versions(limit=_EXERCISE_HISTORY_LIMIT),
        profile,
        pitch.anchor if pitch is not None else None,
    )
    if _exercise_library is not None and _exercise_library[0] == built_from:
        return _exercise_library[1]
    results: list[AnalysisResult] = []
    jobs, _ = store.list(
        kind="analyze",
        status="done",
        limit=_EXERCISE_HISTORY_LIMIT,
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
    library = ExerciseLibraryView.model_validate(
        present_exercise_library(
            results, profile, pitch_anchor_hz=pitch.anchor if pitch is not None else None
        )
    )
    _exercise_library = (built_from, library)
    return library


def config_view_response(config: UserConfig) -> AppConfigView:
    """Render the persisted user config + legal values as the /config payload."""
    view = AppConfigView(
        whisper_model=config.whisper_model,
        whisper_backend=config.whisper_backend,
        supported_models=tuple(SUPPORTED_MODELS),
        supported_backends=tuple(SUPPORTED_BACKENDS),
        goal_profile=config.goal_profile,
        goal_profile_chosen=config.goal_profile_chosen,
        goal_profile_origin=config.goal_profile_origin,
        show_classification=config.show_classification,
        capabilities=capabilities(),
        analysis_settings=analysis_settings_payload(
            AnalysisSettings(
                pitch_floor=config.pitch_floor,
                pitch_ceiling=config.pitch_ceiling,
                formant_mode=config.formant_mode,
                sibilant_method=config.sibilant_method,
            ).to_analysis_config(default_goal_profile=config.goal_profile),
            model=config.whisper_model,
            backend=config.whisper_backend,
        ),
    )
    return view


@router.get("/config", response_model=AppConfigView)
async def get_config() -> AppConfigView:
    """Return the user's persisted preferences and the list of legal values.

    The dashboard reads this on first paint to seed the model selector with
    both the user's saved default and the full set of supported sizes, so
    the dropdown stays in sync with whatever the CLI just wrote.
    """
    return config_view_response(load_config())


@router.put(
    "/config",
    response_model=AppConfigView,
    responses={
        400: {"model": ApiErrorEnvelope},
        401: {"model": ApiErrorEnvelope},
        403: {"model": ApiErrorEnvelope},
    },
)
async def update_config(update: ConfigUpdate) -> AppConfigView:
    """Persist user defaults shared by the CLI and dashboard."""
    try:
        config = await asyncio.to_thread(
            persist_config_update,
            whisper_model=update.whisper_model,
            whisper_backend=update.whisper_backend,
            goal_profile=update.goal_profile,
            show_classification=update.show_classification,
            pitch_floor=update.pitch_floor,
            pitch_ceiling=update.pitch_ceiling,
            formant_mode=update.formant_mode,
            sibilant_method=update.sibilant_method,
        )
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_CONFIG_VALIDATION,
                message=str(exc),
                status=422,
            ),
        ) from exc
    return config_view_response(config)


@router.get("/preferences")
async def get_preferences() -> JSONResponse:
    """Return the user's structured web preferences (the redesign's store).

    Target-band overrides, per-surface layout descriptors, and display prefs.
    The frontend prefs.ts store fetches this once on boot and caches it. The
    ``ETag`` header identifies this version for a conditional PATCH.
    """
    # Do not add a plain response model: TargetOverride.to_dict omits unset
    # values and LayoutBlock.to_dict omits empty fields. exclude_none is too
    # broad to preserve that field-specific wire contract.
    prefs = load_preferences()
    return JSONResponse(prefs.to_dict(), headers={"ETag": preferences_etag(prefs)})


@router.patch(
    "/preferences",
    responses={
        400: {"model": ApiErrorEnvelope},
        401: {"model": ApiErrorEnvelope},
        403: {"model": ApiErrorEnvelope},
        409: {"model": ApiErrorEnvelope},
    },
)
async def update_preferences(
    patch: PreferencesPatch,
    if_match: Annotated[str | None, Header()] = None,
) -> JSONResponse:
    """Apply a partial update to the preferences document.

    Omitted sections are left untouched; a ``target_overrides`` metric mapped
    to ``null`` clears that override. Domain validation (low < high, known
    display vocab) raises 422; layout catalog-legality is validated separately
    (added with the UI catalog). With ``If-Match``, the update applies only
    when the stored preferences still have that ``ETag``, and returns
    409 ``preferences_conflict`` otherwise; without it the update always merges.
    A stored file that cannot be read returns 500 ``preferences_save_failed``
    and stays unchanged.
    """
    try:
        target_overrides: dict[str, TargetOverride | None] | None = None
        if patch.target_overrides is not None:
            target_overrides = {
                metric: (
                    None
                    if dto is None
                    else TargetOverride(
                        low=dto.low, high=dto.high, anchor=dto.anchor, step_context=dto.step_context
                    )
                )
                for metric, dto in patch.target_overrides.items()
            }
            # A new pitch anchor is rejected outside the range target derivation reads.
            pitch = target_overrides.get("pitch")
            if (
                pitch is not None
                and pitch.anchor is not None
                and not (MIN_PITCH_TARGET_HZ <= pitch.anchor <= MAX_PITCH_TARGET_HZ)
            ):
                raise ValueError("target_overrides.pitch.anchor must be within 60-700 Hz.")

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

        display: dict[str, str] | None = None
        if patch.display is not None:
            # Forward only fields present in the request. DTO defaults keep the
            # standalone schema useful, while model_fields_set distinguishes a
            # missing field from a field the client intentionally changed.
            display = {
                field: getattr(patch.display, field)
                for field in ("resonance_unit", "default_timeline_zoom")
                if field in patch.display.model_fields_set
            }

        surface_display: dict[str, dict[str, str | int | bool] | None] | None = None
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
                        for field in SURFACE_DISPLAY_FIELDS
                        if field in dto.model_fields_set
                    }
                )
                for surface, dto in patch.surface_display.items()
            }

        updated = await asyncio.to_thread(
            persist_preferences_patch,
            target_overrides=target_overrides,
            layout=layout,
            display=display,
            surface_display=surface_display,
            if_match=if_match,
        )
    except PreferencesConflictError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_PREFERENCES_CONFLICT,
                message="Preferences changed since this page read them. Reload them before saving.",
                status=409,
            ),
        ) from exc
    except ValueError as exc:
        raise RaisedApiError(
            ApiError(
                code=CODE_PREFERENCES_VALIDATION,
                message=str(exc),
                status=422,
            ),
        ) from exc
    except OSError as exc:
        logger.error("Failed to persist preferences: %s", exc)
        raise RaisedApiError(
            ApiError(
                code=CODE_PREFERENCES_SAVE_FAILED,
                message="Could not save the preferences.",
                status=500,
            ),
        ) from exc
    return JSONResponse(updated.to_dict(), headers={"ETag": preferences_etag(updated)})


@router.get("/ui/catalog")
async def get_ui_catalog() -> JSONResponse:
    """Enumerate surfaces → legal block types / fields / caps for layout editing.

    The frontend reads this to drive the "Customize" mode (add/swap/reorder) and
    never invents ids; every layout PATCH is validated against the same catalog.
    """
    return JSONResponse(build_ui_catalog())


@router.get("/profiles", response_model=ProfilesView)
async def get_profiles() -> ProfilesView:
    """Return metadata for the four built-in voice goal profiles.

    The dashboard uses this to populate a profile selector and to render
    target-band highlighting per profile. Reference profiles share the
    underlying band data (already exposed via the per-result ``ranges``
    payload) — what differs is which band each profile targets.
    """
    return ProfilesView(
        profiles=tuple(profile_view(profile) for profile in BUILTIN_PROFILES.values()),
        default_profile=UNCHOSEN_PROFILE_KEY,
    )


def profile_view(profile: VoiceGoalProfile) -> ProfileView:
    """One built-in profile as ``/profiles`` lists it."""
    target_bands: dict[str, TargetBandView | None] = {}
    for metric in profile.target_labels:
        band = presentation.target_band(profile, metric)
        target_bands[metric] = (
            None if band is None else TargetBandView(low=band["low"], high=band["high"])
        )
    return ProfileView(
        key=profile.key,
        display_name=profile.display_name,
        description=profile.description,
        target_labels=dict(profile.target_labels),
        classify_metrics=tuple(sorted(profile.classify_metrics)),
        target_bands=target_bands,
        target_directions=dict(profile.target_directions),
    )
