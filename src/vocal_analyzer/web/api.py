"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import asyncio
import atexit
import json
import logging
import mimetypes
import os
import queue
import shutil
import tempfile
import uuid
from collections.abc import AsyncIterator, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

from fastapi import APIRouter, Form, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from starlette.responses import Response

from vocal_analyzer.capabilities import capabilities
from vocal_analyzer.cli.config import load_config, persist_config_update
from vocal_analyzer.cli.enrollment_cmd import (
    EnrollmentModelMissingError,
    NeuralUnavailableError,
    enroll_from_audio,
)
from vocal_analyzer.engine.alignment import (
    DEFAULT_ALIGNMENT_LANGUAGE,
    AlignmentBackendError,
    AlignmentUnavailableError,
    build_alignment_data,
)
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    AnalysisWorkspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.analyzer import (
    analyze_workspace as _analyze_workspace,
)
from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
)
from vocal_analyzer.engine.timeline import (
    extract_timeline_from_workspace as _extract_timeline_from_workspace,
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
    BandOverride,
    VoiceGoalProfile,
    get_profile,
    resolve_effective_profile,
)
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    MetricRanges,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.models.timeline import (
    AlignmentData,
    AlignmentLayerState,
    SegmentLayerStatus,
    TimelineData,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment
from vocal_analyzer.storage.enrollments import (
    delete_enrollment,
    list_enrollments,
    sanitize_name,
)
from vocal_analyzer.storage.jobs import SESSION_HEADLINE_KEYS, Job, JobStore
from vocal_analyzer.storage.jobs import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import (
    build_evidence_status,
    build_evidence_status_catalog,
    build_metric_displays,
    metric_display_to_dict,
)
from vocal_analyzer.visualizations.vowel_charts import (
    render_vowel_bars_svg,
    render_vowel_space_svg,
)
from vocal_analyzer.web.docs_registry import METRIC_DOCS
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.config import AppConfigView, ConfigUpdate
from vocal_analyzer.web.dto.exercises import ExerciseLibraryView
from vocal_analyzer.web.dto.practice import PracticeRecordCreate
from vocal_analyzer.web.dto.preferences import PreferencesPatch
from vocal_analyzer.web.dto.reference import ReferenceList, ReferenceView
from vocal_analyzer.web.errors import (
    CODE_AUDIO_NOT_FOUND,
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
    CODE_SESSION_NOT_FOUND,
    CODE_SESSION_READ_FAILED,
    CODE_UPLOAD_TOO_LARGE,
    CODE_VALIDATION_FAILED,
    ApiError,
    api_error_response,
    format_pydantic_message,
)
from vocal_analyzer.web.events import JobEvent, JobEventBus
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

ANALYSIS_WORKERS_ENV_VAR: Final[str] = "VOCAL_ANALYZER_ANALYSIS_WORKERS"
DEFAULT_ANALYSIS_WORKERS: Final[int] = 2


def _resolve_analysis_workers() -> int:
    """Resolve the analysis thread-pool size from the environment.

    Both uploaded jobs and (later) finalized realtime sessions submit
    analysis to this shared pool, so a deployment expecting concurrent
    live + upload use can raise the worker count via
    ``VOCAL_ANALYZER_ANALYSIS_WORKERS``. Unset, non-integer, or
    non-positive values fall back to ``DEFAULT_ANALYSIS_WORKERS`` rather
    than failing import.
    """
    raw = os.environ.get(ANALYSIS_WORKERS_ENV_VAR, "").strip()
    if not raw:
        return DEFAULT_ANALYSIS_WORKERS
    try:
        workers = int(raw)
    except ValueError:
        logger.warning(
            "Ignoring invalid %s=%r; expected a positive integer.",
            ANALYSIS_WORKERS_ENV_VAR,
            raw,
        )
        return DEFAULT_ANALYSIS_WORKERS
    if workers < 1:
        logger.warning(
            "Ignoring %s=%r; worker count must be >= 1.",
            ANALYSIS_WORKERS_ENV_VAR,
            raw,
        )
        return DEFAULT_ANALYSIS_WORKERS
    return workers


_executor = ThreadPoolExecutor(max_workers=_resolve_analysis_workers())
_event_bus = JobEventBus()
_job_store: JobStore | None = None
_upload_dir = Path(tempfile.mkdtemp(prefix="vocal-analyzer-"))
UPLOAD_SIZE_LIMIT_BYTES = 500 * 1024 * 1024
UPLOAD_READ_CHUNK_BYTES = 1024 * 1024
# Conservative to accommodate slow transcription of long recordings on
# limited CPU. Heartbeat auto-refreshes on every `_update_job` call, so
# the effective ceiling is whatever the longest silent stretch inside a
# worker turns out to be.
WATCHDOG_TIMEOUT_SECONDS = 30 * 60
WATCHDOG_STUCK_ERROR_MESSAGE = (
    f"Analysis stalled after {WATCHDOG_TIMEOUT_SECONDS // 60} minutes "
    "with no progress. Try a shorter recording or a smaller whisper "
    "model, then re-run."
)
TERMINAL_JOB_STATUSES = {"done", "error"}
# Top-level module names considered "optional transcription dependencies".
# An ImportError inside the transcription try-block is re-classified as
# "unavailable" (with an install hint) only if the failing module is in
# this set. Any other ImportError — notably first-party module failures
# (vocal_analyzer.engine.vowel_formants, models.timeline) — falls through
# to the generic error handler so a refactor breakage can't be disguised
# as a missing install. See PR #89 second-review Important #2.
_OPTIONAL_TRANSCRIPTION_MODULES: frozenset[str] = frozenset(
    {
        "faster_whisper",
        "ctranslate2",
        "mlx",
        "mlx_whisper",
        "onnxruntime",
    }
)
FRONTEND_RANGES: dict[str, MetricRanges] = {
    "pitch": PITCH_RANGES,
    "formant_dispersion": FORMANT_DISPERSION_RANGES,
}

# The default expressiveness target band (pitch SD, semitones). Unlike pitch
# and resonance this is profile-agnostic — there is no gendered reference
# range for expressiveness — so the band is a typical-conversational-speech
# span the user can reshape via target_overrides["expressiveness"]. Matches
# the band Home's standing strip has always drawn (3-6 ST).
EXPRESSIVENESS_METRIC: Final = "expressiveness"
_EXPRESSIVENESS_DEFAULT_BAND: Final[dict[str, float]] = {"low": 3.0, "high": 6.0}


def _expressiveness_band(profile: VoiceGoalProfile) -> dict[str, float] | None:
    """The expressiveness target band the surfaces should draw.

    None for a tracking-only profile (consistent with pitch/resonance: no
    targets means no bands anywhere). A saved override reshapes the default;
    a degenerate override (low >= high) falls back rather than rendering an
    inverted band — the Settings write path validates edits.
    """
    if not profile.target_labels:
        return None
    override = load_preferences().target_overrides.get(EXPRESSIVENESS_METRIC)
    low = override.low if override and override.low is not None else None
    high = override.high if override and override.high is not None else None
    if low is None:
        low = _EXPRESSIVENESS_DEFAULT_BAND["low"]
    if high is None:
        high = _EXPRESSIVENESS_DEFAULT_BAND["high"]
    if not low < high:
        return dict(_EXPRESSIVENESS_DEFAULT_BAND)
    return {"low": low, "high": high}


# Headline metrics surfaced per session (Home library + standing strip + trend).
# One canonical default field per family, matching the registry policy so Home
# and Studio agree (resonance = formant dispersion). The storage layer owns the
# key set — it denormalizes exactly these scalars into the jobs table — so this
# is an alias of that single source of truth, not a second copy to keep in sync.
_HEADLINE_METRIC_KEYS: Final = SESSION_HEADLINE_KEYS


def _preference_overrides() -> dict[str, BandOverride]:
    """Build the resolution-layer overrides from the saved web preferences."""
    return {
        metric: BandOverride(low=override.low, high=override.high)
        for metric, override in load_preferences().target_overrides.items()
    }


def _effective_profile_for_result(result: AnalysisResult) -> VoiceGoalProfile:
    """Resolve the effective goal profile used to render a result.

    Layers the user's saved target-band overrides over the result's base
    profile, so the whole app reads one resolved profile (the editability
    keystone).

    Classification (gender coding) is always attached here: whether it SHOWS
    is a per-surface display decision the client resolves (vaGenderPrefs —
    global config default + preferences.json surface_display override), and a
    surface pinned "on" needs the data even when the global default is off.
    The CLI keeps honoring the config flag through its own render path.
    """
    return resolve_effective_profile(
        get_profile(result.goal_profile),
        _preference_overrides(),
        show_classification=True,
    )


def _current_effective_profile() -> VoiceGoalProfile:
    """Resolve the effective profile for surfaces with no single result in hand
    (Home trend / standing strip): base = the user's selected goal profile."""
    config = load_config()
    return resolve_effective_profile(
        get_profile(config.goal_profile),
        _preference_overrides(),
        show_classification=config.show_classification,
    )


def _target_band(profile: VoiceGoalProfile, metric_key: str) -> dict[str, float] | None:
    """Return the {low, high} of the band the profile targets for a metric."""
    ranges = profile.metric_targets.get(metric_key)
    label = profile.target_labels.get(metric_key)
    if ranges is None or label is None:
        return None
    band = getattr(ranges, label, None)
    if band is None:
        return None
    return {"low": band.low, "high": band.high}


def run_workspace_analysis(
    workspace: AnalysisWorkspace,
    *,
    config: AnalysisConfig,
    transcript_segments: list[TranscriptSegment] | None = None,
) -> AnalysisResult:
    """Analyze an already-prepared acoustic workspace."""
    return _analyze_workspace(
        workspace,
        config=config,
        transcript_segments=transcript_segments,
    )


def extract_timeline_from_prepared_workspace(workspace: AnalysisWorkspace) -> TimelineData:
    """Extract timeline data from a prepared workspace."""
    return _extract_timeline_from_workspace(workspace)


def _format_validation_error(exc: ValidationError) -> str:
    """Render a Pydantic ValidationError as a one-line 422 message."""
    return format_pydantic_message(exc.errors())


def _settings_from_form(
    *,
    pitch_floor: float | None,
    pitch_ceiling: float | None,
    formant_mode: str | None,
    adaptive_pitch: str | None,
    optimize_formant_ceiling: str | None,
    model: str | None,
    backend: str | None,
    goal_profile: str | None,
    sibilant_method: str | None,
    alignment_backend: str | None,
    alignment_language: str | None,
    speaker_similarity_method: str | None,
    speaker_reference: str | None,
) -> AnalysisSettings:
    """Build an AnalysisSettings from sidebar form fields.

    ``ValidationError`` is normalised to ``ValueError`` so the route
    handler can convert it into a ``CODE_VALIDATION_FAILED`` envelope
    without leaking pydantic internals into the wire format.
    """
    # These come straight off the HTML form as raw strings; AnalysisSettings'
    # ``mode="before"`` field validators coerce them (e.g. "true" -> bool,
    # the model/backend aliases -> whisper_* fields). model_validate is the
    # type-clean entry point for that loosely-typed input.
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
        raise ValueError(_format_validation_error(exc)) from exc


def _serialize_range(rng: MetricRanges) -> dict[str, Any]:
    """Convert a metric range into the JSON payload expected by the frontend."""
    return {
        "metric_name": rng.metric_name,
        "unit": rng.unit,
        "masculine": {"low": rng.masculine.low, "high": rng.masculine.high},
        "androgynous": {"low": rng.androgynous.low, "high": rng.androgynous.high},
        "feminine": {"low": rng.feminine.low, "high": rng.feminine.high},
    }


def _unavailable_alignment_data(
    *,
    requested_backend: str,
    language: str,
    state: AlignmentLayerState = "unavailable",
    reason: str,
    message: str,
) -> AlignmentData:
    status = SegmentLayerStatus(state=state, reason=reason, message=message)
    return AlignmentData(
        backend_name=None,
        requested_backend=requested_backend,
        language=language,
        word_status=status,
        phone_status=status,
        vowel_status=status,
    )


def _safe_build_alignment_data(
    *,
    transcript: TranscriptResult | None,
    requested_backend: str,
    language: str,
) -> AlignmentData:
    """Build alignment payloads without relabeling alignment failures."""
    try:
        if requested_backend != "transcript":
            logger.info(
                "Alignment backend %r requested; using transcript fallback "
                "until forced alignment is wired into the web path.",
                requested_backend,
            )
        return build_alignment_data(
            transcript=transcript,
            requested_backend=requested_backend,
            language=language,
        )
    except (AlignmentBackendError, AlignmentUnavailableError) as exc:
        logger.info("Alignment unavailable for web payload: %s", exc)
        return _unavailable_alignment_data(
            requested_backend=requested_backend,
            language=language,
            reason="alignment_unavailable",
            message=str(exc),
        )
    except Exception:
        logger.exception("Alignment payload construction failed.")
        return _unavailable_alignment_data(
            requested_backend=requested_backend,
            language=language,
            state="error",
            reason="alignment_error",
            message="Alignment failed, so aligned segment layers are unavailable.",
        )


def _attach_alignment_to_timeline(
    timeline: TimelineData,
    alignment_data: AlignmentData,
) -> None:
    timeline.word_segments = list(alignment_data.word_segments)
    timeline.phone_segments = list(alignment_data.phone_segments)
    timeline.vowel_segments = list(alignment_data.vowel_segments)


def _mark_job_terminal(job_id: str, *, status: str, error: str | None = None) -> None:
    """Record a terminal job state and completion timestamp."""
    fields: dict[str, Any] = {"status": status, "error": error}
    if status == "done":
        job = _get_job_store().get(job_id)
        if job is not None and job.label is None:
            fields["label"] = job.filename or job.id
    _update_job(job_id, **fields)


def _job_to_snapshot(job: Job) -> dict[str, Any]:
    error_message = None
    if job.error:
        error_message = job.error.get("message") or job.error.get("error")
    return {
        "status": job.status,
        "progress": job.message or job.phase,
        "filename": job.filename,
        "audio_path": job.audio_path,
        "result": job.result,
        "error": error_message,
        "label": job.label,
        "timestamp": job.created_at,
        "phase": job.phase,
    }


def _job_event_payload(job: Job | dict[str, Any]) -> dict[str, Any]:
    snapshot = _job_to_snapshot(job) if isinstance(job, Job) else job
    status = str(snapshot.get("status") or "queued")
    fractions = {
        "queued": 0.0,
        "transcribing": 0.35,
        "analyzing": 0.7,
        "done": 1.0,
        "error": 1.0,
    }
    return {
        "phase": status,
        "fraction": fractions.get(status, 0.0),
        "message": snapshot.get("progress") or status,
        "filename": snapshot.get("filename"),
    }


def _publish_job_update(job_id: str, job: Job) -> None:
    status = job.status
    if status == "done":
        _event_bus.publish(job_id, JobEvent("done", {"job_id": job_id}))
    elif status == "error":
        _event_bus.publish(
            job_id,
            JobEvent(
                "error",
                {
                    "code": CODE_JOB_NOT_COMPLETE,
                    "message": (job.error or {}).get("message") or "Analysis failed",
                },
            ),
        )
    else:
        _event_bus.publish(job_id, JobEvent("progress", _job_event_payload(job)))


def _get_job_store() -> JobStore:
    global _job_store
    if _job_store is None:
        _job_store = JobStore()
    return _job_store


def _update_job(job_id: str, **fields: Any) -> bool:
    """Atomically update a durable job record if it still exists."""
    store_fields: dict[str, Any] = {}
    if "status" in fields:
        store_fields["status"] = fields["status"]
        store_fields.setdefault("phase", fields["status"])
    if "phase" in fields:
        store_fields["phase"] = fields["phase"]
    if "progress" in fields:
        store_fields["message"] = fields["progress"]
    if "message" in fields:
        store_fields["message"] = fields["message"]
    if "result" in fields:
        store_fields["result"] = fields["result"]
    if "label" in fields:
        store_fields["label"] = fields["label"]
    if "error" in fields:
        error = fields["error"]
        store_fields["error"] = (
            {"code": CODE_JOB_NOT_COMPLETE, "message": error} if isinstance(error, str) else error
        )

    try:
        updated = _get_job_store().update(job_id, **store_fields)
    except JobSchemaError:
        raise
    except Exception as exc:
        logger.exception("Failed to update job %s.", job_id)
        message = f"Failed to persist job state: {exc!r}"
        _event_bus.publish(
            job_id,
            JobEvent(
                "error",
                {
                    "code": CODE_JOB_NOT_COMPLETE,
                    "message": message,
                },
            ),
        )
        raise RuntimeError(message) from exc
    if updated is None:
        return False
    _publish_job_update(job_id, updated)
    return True


def _get_job_snapshot(job_id: str) -> dict[str, Any] | None:
    """Return a route-friendly copy of one durable job."""
    job = _get_job_store().get(job_id)
    return None if job is None else _job_to_snapshot(job)


def _job_read_error_response(message: str = "Failed to read job data.") -> JSONResponse:
    logger.exception(message)
    return api_error_response(
        ApiError(
            code=CODE_JOB_READ_FAILED,
            message=message,
            status=500,
        )
    )


def _session_read_error_response(
    message: str = "Failed to read session data.",
) -> JSONResponse:
    logger.exception(message)
    return api_error_response(
        ApiError(
            code=CODE_SESSION_READ_FAILED,
            message=message,
            status=500,
        )
    )


def _watchdog_check(now: float | None = None) -> None:
    """Flip non-terminal jobs with stale heartbeats to ``error``.

    Check-and-flip happens in one critical section. If it were split
    into collect-under-lock / mark-outside-lock, a worker that finished
    between the two could land ``done`` first and then have it
    overwritten with ``error``, silently dropping a legitimate result.
    Holding the lock across the write is cheap — the work is a dict
    mutation.
    """
    current_time = datetime.fromtimestamp(now, tz=UTC) if now is not None else datetime.now(UTC)
    cutoff = current_time - timedelta(seconds=WATCHDOG_TIMEOUT_SECONDS)
    try:
        active, _ = _get_job_store().list(
            kind="analyze",
            limit=10_000,
            skip_read_errors=True,
        )
    except (JobSchemaError, OSError, json.JSONDecodeError, ValueError):
        logger.exception("Watchdog skipped job scan after a storage read failure.")
        return
    flipped_job_ids: list[str] = []
    for job in active:
        if job.status in TERMINAL_JOB_STATUSES:
            continue
        try:
            updated_at = datetime.fromisoformat(job.updated_at)
        except ValueError:
            logger.warning("Watchdog: job %s has invalid updated_at.", job.id)
            continue
        if updated_at > cutoff:
            continue
        if job.status == "held":
            # An abandoned hold (the recap was never resolved). Erroring it
            # would strand the WAV with no API path to remove it; delete the
            # job and its audio — that is the held design's bounded lifetime.
            # Status-guarded: a Save that just transitioned the job out of
            # `held` must not lose its audio to this sweep.
            try:
                if _get_job_store().delete_if_status(job.id, "held"):
                    logger.warning(
                        "Watchdog: deleted held job %s — abandoned for >%ds "
                        "without a Save/Discard decision.",
                        job.id,
                        WATCHDOG_TIMEOUT_SECONDS,
                    )
            except OSError:
                logger.exception("Watchdog: failed to delete stale held job %s.", job.id)
            continue
        if _update_job(
            job.id,
            status="error",
            error=WATCHDOG_STUCK_ERROR_MESSAGE,
        ):
            flipped_job_ids.append(job.id)

    for job_id in flipped_job_ids:
        logger.error(
            "Watchdog: job %s had no heartbeat for >%ds — marked errored.",
            job_id,
            WATCHDOG_TIMEOUT_SECONDS,
        )


def _expire_jobs(now: float | None = None) -> None:
    """Run lightweight maintenance for durable jobs."""
    _watchdog_check(now=now)


def reconcile_abandoned_jobs() -> None:
    """Mark in-progress jobs from a previous process as errored on startup."""
    try:
        jobs, _ = _get_job_store().list(kind="analyze", limit=10_000)
    except Exception:
        logger.exception("Failed to reconcile abandoned jobs on startup.")
        return
    for job in jobs:
        if job.status in TERMINAL_JOB_STATUSES:
            continue
        if job.status == "held":
            # The recap that owned this hold died with the previous process —
            # nothing can resolve it now. Delete (status-guarded) rather than
            # error: an errored ex-hold would strand the WAV forever.
            try:
                if _get_job_store().delete_if_status(job.id, "held"):
                    logger.warning(
                        "Reconcile: deleted held job %s from a previous process.",
                        job.id,
                    )
            except OSError:
                logger.exception("Reconcile: failed to delete held job %s.", job.id)
            continue
        _update_job(
            job.id,
            status="error",
            error="Process restarted before analysis completed.",
        )


def shutdown_resources() -> None:
    """Clean up executor threads and temporary upload artifacts."""
    _executor.shutdown(wait=False, cancel_futures=True)

    if _upload_dir.exists():
        for leftover_path in _upload_dir.iterdir():
            if leftover_path.is_file():
                _safe_unlink(leftover_path)
        with suppress(OSError):
            _upload_dir.rmdir()


def _safe_unlink(path: Path) -> None:
    """Best-effort file deletion that never crashes request handling.

    A failure here means a temporary upload artifact is leaking on the
    filesystem — that's a real resource leak (disk fill, eventual
    write failures), not a cosmetic warning. Logged at error level so
    it surfaces in monitoring; the call is still best-effort because
    raising during cleanup would cascade into the request handler.
    """
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.error("Failed to remove temporary file %s.", path, exc_info=True)


def _safe_unlink_paths(paths: Iterable[Path]) -> None:
    """Best-effort cleanup for a batch of files."""
    for path in paths:
        _safe_unlink(path)


async def _iter_upload_chunks(upload: UploadFile) -> AsyncIterator[bytes]:
    """Yield upload chunks until EOF without blocking the event loop."""
    while True:
        chunk = await upload.read(UPLOAD_READ_CHUNK_BYTES)
        if not chunk:
            break
        yield chunk


async def _save_bounded_upload(upload: UploadFile, destination: Path) -> bool:
    """Persist an upload while enforcing the shared web upload size limit.

    Returns ``True`` when the upload exceeded ``UPLOAD_SIZE_LIMIT_BYTES``.
    Cleanup is left to the caller so every route can map the outcome to its
    own structured API error envelope after the file handle has closed.
    """
    bytes_written = 0
    upload_too_large = False
    with destination.open("wb") as handle:
        async for chunk in _iter_upload_chunks(upload):
            bytes_written += len(chunk)
            if bytes_written > UPLOAD_SIZE_LIMIT_BYTES:
                upload_too_large = True
                break
            handle.write(chunk)
    return upload_too_large


def submit_analysis_job_from_audio(
    audio_path: Path,
    *,
    filename: str,
    settings: AnalysisSettings | None = None,
    move_audio: bool = False,
    hold: bool = False,
    label: str | None = None,
) -> str:
    """Create a durable analysis job from an existing local audio artifact.

    With ``hold=True`` the job is created in the ``held`` status and analysis
    is NOT submitted: the audio is safe on disk while the user decides whether
    to keep the take (``POST /jobs/{id}/analyze``) or drop it (``DELETE
    /sessions/{id}``). ``label`` pre-names the eventual session (held practice
    takes carry their exercise title; unlabeled jobs fall back to the filename
    at completion).
    """
    settings = AnalysisSettings() if settings is None else settings
    user_config = load_config()
    config = settings.to_analysis_config(
        default_goal_profile=user_config.goal_profile,
    )
    whisper_model = settings.resolved_whisper_model(
        default=user_config.whisper_model,
    )
    whisper_backend = settings.resolved_whisper_backend(
        default=user_config.whisper_backend,
    )

    job_id = str(uuid.uuid4())[:8]
    safe_filename = Path(filename).name or "realtime-session.wav"
    store = _get_job_store()
    durable_audio = store.artifact_path(job_id, safe_filename)
    durable_audio.parent.mkdir(parents=True, exist_ok=True)
    try:
        if move_audio:
            shutil.move(str(audio_path), durable_audio)
        else:
            shutil.copy2(audio_path, durable_audio)
        job = Job.new(
            id=job_id,
            input=settings.model_dump(mode="json", exclude_none=True),
            audio_path=str(durable_audio),
            filename=safe_filename,
            label=label,
        )
        if hold:
            job = job.with_updates(
                status="held",
                phase="held",
                message="Held — waiting for save",
            )
        store.create(job)
    except Exception:
        _safe_unlink(durable_audio)
        logger.exception("Failed to create analysis job from %s.", audio_path)
        raise

    if hold:
        return job_id
    _executor.submit(
        _run_analysis,
        job_id,
        durable_audio,
        config,
        whisper_model,
        whisper_backend,
        settings.resolved_alignment_backend(),
        settings.resolved_alignment_language(),
    )
    return job_id


atexit.register(shutdown_resources)


def _run_analysis(
    job_id: str,
    audio_path: Path,
    config: AnalysisConfig | None = None,
    whisper_model: str | None = None,
    whisper_backend: str | None = None,
    alignment_backend: str = "transcript",
    alignment_language: str = DEFAULT_ALIGNMENT_LANGUAGE,
) -> None:
    """Run full analysis + timeline extraction in a background thread.

    ``config`` defaults to a fresh ``AnalysisConfig()`` so background
    workers triggered without sidebar overrides keep the historical
    behaviour. ``whisper_model`` defaults to the persisted user config so
    the web flow mirrors the CLI default.
    """
    try:
        if not _update_job(job_id, status="analyzing", progress="Loading audio..."):
            return

        sound = load_audio(audio_path)
        if config is None:
            config = AnalysisConfig()
        requested_alignment_backend = alignment_backend
        resolved_alignment_language = alignment_language

        # Transcribe before analysis so the word_gated sibilant path can
        # consume the segments. Segment-level formants still run after
        # analysis because they need voiced_times + the auto-selected
        # formant ceiling that the analyzer produces.
        transcript = None
        transcript_status = None
        try:
            if not _update_job(
                job_id,
                status="transcribing",
                progress="Transcribing with Whisper...",
            ):
                return
            from vocal_analyzer.engine.transcription import (
                WhisperNotAvailableError,
                transcribe_audio,
            )

            user_config = load_config()
            effective_model = whisper_model or user_config.whisper_model
            effective_backend = whisper_backend or user_config.whisper_backend
            transcript = transcribe_audio(
                audio_path,
                model_name=effective_model,
                backend=effective_backend,
            )
            transcript_status = {
                "state": "available",
                "model": effective_model,
                "requested_backend": effective_backend,
                "backend": getattr(transcript, "backend_name", None) or effective_backend,
            }
        except WhisperNotAvailableError:
            logger.info("Skipping transcription because Whisper is unavailable.")
            if config.sibilant_method == "word_gated":
                message = (
                    "Transcription unavailable, so the word-gated sibilant "
                    "analysis cannot run. Install with: "
                    "uv sync --extra transcribe"
                )
            else:
                message = "Transcription unavailable for this recording."
            transcript_status = {"state": "unavailable", "message": message}
        except ImportError as exc:
            failed_module = (exc.name or "").split(".", 1)[0]
            if failed_module in _OPTIONAL_TRANSCRIPTION_MODULES:
                logger.exception(
                    "Skipping transcription because optional dependency %r "
                    "could not be imported (job %s).",
                    failed_module,
                    job_id,
                )
                if config.sibilant_method == "word_gated":
                    message = (
                        "Transcription unavailable, so the word-gated sibilant "
                        "analysis cannot run. An optional dependency could "
                        "not be imported. Install with: "
                        "uv sync --extra transcribe"
                    )
                else:
                    message = (
                        "Transcription unavailable: an optional dependency "
                        "could not be imported. Install with: "
                        "uv sync --extra transcribe"
                    )
                transcript_status = {
                    "state": "unavailable",
                    "message": message,
                }
            else:
                logger.exception(
                    "Transcription failed during web analysis for job %s "
                    "due to non-optional ImportError (module=%r).",
                    job_id,
                    failed_module,
                )
                transcript_status = {
                    "state": "error",
                    "message": (
                        "Transcription failed, so these results do not include transcript data."
                    ),
                }
        except Exception:
            logger.exception("Transcription failed during web analysis for job %s.", job_id)
            transcript_status = {
                "state": "error",
                "message": (
                    "Transcription failed, so these results do not include transcript data."
                ),
            }

        if not _update_job(
            job_id,
            status="analyzing",
            progress="Extracting pitch, formants, HNR...",
        ):
            return
        workspace = prepare_analysis_workspace(
            sound,
            config=config,
        )
        result = run_workspace_analysis(
            workspace,
            config=config,
            transcript_segments=(transcript.segments if transcript is not None else None),
        )
        analysis_payload = result.to_dict()
        selected_formant_ceiling = result.formants.formant_ceiling_hz
        pitch_median = result.pitch.median

        if not _update_job(job_id, progress="Building timeline data..."):
            return
        timeline = extract_timeline_from_prepared_workspace(workspace)

        # Alignment payloads are independent of segment-level formants.
        # Keep this outside the segment-formants try block so alignment
        # failures do not get mislabeled as formant failures and vice versa.
        transcript_data = None
        alignment_data = _safe_build_alignment_data(
            transcript=transcript,
            requested_backend=requested_alignment_backend,
            language=resolved_alignment_language,
        )
        _attach_alignment_to_timeline(timeline, alignment_data)

        # Attach segment-level formants now that analysis is done.
        # Guarded by the voiced_times rehydration-landmine check (#83)
        # because extract_segment_formants dereferences it directly.
        if transcript is not None:
            if result.voiced_times is None:
                logger.error(
                    "Rehydration landmine hit for job %s: AnalysisResult.voiced_times "
                    "sidecar is missing on a live analysis result. This indicates a "
                    "bug in the analyzer pipeline — voiced_times should always be "
                    "populated by the pitch frame track during fresh analysis.",
                    job_id,
                )
                transcript_status = {
                    "state": "error",
                    "message": (
                        "Internal error: analysis state is incomplete "
                        "(voiced_times sidecar missing). Please retry the "
                        "analysis; if the problem persists, re-record the audio."
                    ),
                }
            else:
                try:
                    from vocal_analyzer.engine.vowel_formants import (
                        extract_segment_formants,
                    )

                    vowel_formants = extract_segment_formants(
                        workspace.sound,
                        transcript.segments,
                        result.voiced_times,
                        max_formant=selected_formant_ceiling,
                        pitch_median_hz=pitch_median,
                        formant_obj=(
                            workspace.formant_analysis.formant
                            if workspace.formant_analysis is not None
                            else None
                        ),
                    )
                    transcript.vowel_formants = vowel_formants
                    transcript_data = transcript.to_dict()
                except Exception:
                    logger.exception(
                        "Segment-formant extraction failed during web analysis for job %s.",
                        job_id,
                    )
                    transcript_status = {
                        "state": "error",
                        "message": (
                            "Segment-level formants failed, so these results do "
                            "not include transcript data."
                        ),
                    }

        # Build the canonical metric displays + a data-only summary paragraph.
        # Route through the resolved profile so saved target-band overrides and
        # the gender-coding toggle take effect (behavior-preserving by default).
        effective_profile = _effective_profile_for_result(result)
        metric_displays = build_metric_displays(result, goal_profile=effective_profile)
        metric_payloads = [metric_display_to_dict(m) for m in metric_displays]
        summary = generate_summary(result)

        # Render vowel charts server-side via the shared visualizations
        # module so the dashboard mirrors the standalone HTML report.
        vowel_space_svg = render_vowel_space_svg(result) or None
        vowel_bars_svg = render_vowel_bars_svg(result) or None

        # Build ranges info for the frontend
        ranges_data = {name: _serialize_range(rng) for name, rng in FRONTEND_RANGES.items()}

        web_result_blob = {
            "analysis": analysis_payload,
            "timeline": timeline.to_dict(),
            "alignment": alignment_data.to_dict(),
            "transcript": transcript_data,
            "transcript_status": transcript_status,
            "metrics": metric_payloads,
            "metric_evidence": {
                name: evidence.to_dict() for name, evidence in result.metric_evidence.items()
            },
            "evidence_status": build_evidence_status(metric_displays),
            "summary": summary,
            "ranges": ranges_data,
            # The {low, high} band the user's resolved profile targets per
            # lead metric (overrides applied) — what the Studio verdict and
            # bay meters measure deltas against. None per metric when the
            # profile targets nothing (tracking-only).
            "targets": {
                "pitch": _target_band(effective_profile, PITCH_METRIC),
                "resonance": _target_band(effective_profile, RESONANCE_METRIC),
            },
            "vowel_space_svg": vowel_space_svg,
            "vowel_bars_svg": vowel_bars_svg,
        }

        if not _update_job(job_id, result=web_result_blob, progress="Complete"):
            return
        _mark_job_terminal(job_id, status="done")

    except (AudioLoadError, AudioTooShortError, UnusableAudioError) as e:
        _mark_job_terminal(job_id, status="error", error=str(e))
    except Exception as e:
        logger.exception("Web analysis failed for job %s.", job_id)
        _mark_job_terminal(job_id, status="error", error=f"Analysis failed: {e}")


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
    jobs, _ = _get_job_store().list(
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
) -> JSONResponse:
    """Accept an audio file upload + optional analysis settings.

    Settings come from the dashboard sidebar form as multipart fields and
    flow into ``AnalysisConfig`` overrides. Omitted fields keep their
    dataclass defaults so legacy clients (and the existing test fixtures)
    continue to work without sending any settings.
    """
    if not file.filename:
        return api_error_response(
            ApiError(
                code=CODE_NO_FILE_PROVIDED,
                message="No file provided",
                status=400,
            ),
        )

    try:
        settings = _settings_from_form(
            pitch_floor=pitch_floor,
            pitch_ceiling=pitch_ceiling,
            formant_mode=formant_mode,
            adaptive_pitch=adaptive_pitch,
            optimize_formant_ceiling=optimize_formant_ceiling,
            model=model,
            backend=backend,
            goal_profile=goal_profile,
            sibilant_method=sibilant_method,
            alignment_backend=alignment_backend,
            alignment_language=alignment_language,
            speaker_similarity_method=speaker_similarity_method,
            speaker_reference=speaker_reference,
        )
        user_config = load_config()
        config = settings.to_analysis_config(
            default_goal_profile=user_config.goal_profile,
        )
        whisper_model = settings.resolved_whisper_model(
            default=user_config.whisper_model,
        )
        whisper_backend = settings.resolved_whisper_backend(
            default=user_config.whisper_backend,
        )
    except ValueError as exc:
        return api_error_response(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            ),
        )

    job_id = str(uuid.uuid4())[:8]
    filename = Path(file.filename).name
    store = _get_job_store()
    audio_path = store.artifact_path(job_id, filename)
    audio_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        upload_too_large = await _save_bounded_upload(file, audio_path)
    except OSError:
        logger.exception("Failed to write uploaded audio for job %s.", job_id)
        _safe_unlink(audio_path)
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to save uploaded audio.",
                status=500,
            ),
        )
    finally:
        await file.close()

    if upload_too_large:
        _safe_unlink(audio_path)
        return api_error_response(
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

    _executor.submit(
        _run_analysis,
        job_id,
        audio_path,
        config,
        whisper_model,
        whisper_backend,
        settings.resolved_alignment_backend(),
        settings.resolved_alignment_language(),
    )

    return JSONResponse({"job_id": job_id})


@router.get("/config")
async def get_config() -> JSONResponse:
    """Return the user's persisted preferences and the list of legal values.

    The dashboard reads this on first paint to seed the model selector with
    both the user's saved default and the full set of supported sizes, so
    the dropdown stays in sync with whatever the CLI just wrote.
    """
    config = load_config()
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
        return api_error_response(
            ApiError(
                code=CODE_CONFIG_VALIDATION,
                message=str(exc),
                status=422,
            ),
        )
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
                return api_error_response(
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
                return api_error_response(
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
        return api_error_response(
            ApiError(
                code=CODE_PREFERENCES_VALIDATION,
                message=str(exc),
                status=422,
            ),
        )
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
        return api_error_response(
            ApiError(code=CODE_VALIDATION_FAILED, message=str(exc), status=422),
        )
    except OSError as exc:
        logger.error("Failed to persist practice record: %s", exc)
        return api_error_response(
            ApiError(
                code=CODE_PRACTICE_SAVE_FAILED,
                message="Could not save the practice record.",
                status=500,
            ),
        )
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
        return api_error_response(
            ApiError(
                code=CODE_PRACTICE_DELETE_FAILED,
                message="Could not delete the practice record.",
                status=500,
            ),
        )
    if not removed:
        return api_error_response(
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
        return api_error_response(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        )
    if any(enrollment.name == normalized_name for enrollment in list_enrollments()):
        return api_error_response(
            ApiError(
                code=CODE_REFERENCE_EXISTS,
                message=f"Reference {normalized_name!r} already exists.",
                status=409,
            ),
        )

    filename = Path(file.filename or "reference.wav").name
    audio_path = _upload_dir / f"reference_{uuid.uuid4().hex}_{filename}"
    try:
        upload_too_large = await _save_bounded_upload(file, audio_path)
    except OSError:
        logger.exception("Failed to save uploaded reference audio.")
        _safe_unlink(audio_path)
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to save uploaded audio.",
                status=500,
            ),
        )
    finally:
        await file.close()

    if upload_too_large:
        _safe_unlink(audio_path)
        return api_error_response(
            ApiError(
                code=CODE_UPLOAD_TOO_LARGE,
                message="Upload exceeds 500 MB limit",
                status=413,
            ),
        )

    try:
        enrollment = enroll_from_audio(audio_path, name=normalized_name)
    except NeuralUnavailableError as exc:
        return api_error_response(
            ApiError(
                code=CODE_NEURAL_UNAVAILABLE,
                message=str(exc),
                status=503,
                details={"install_hint": "uv sync --extra neural"},
            ),
        )
    except ValueError as exc:
        return api_error_response(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        )
    except (EnrollmentModelMissingError, FileNotFoundError) as exc:
        return api_error_response(
            ApiError(
                code=CODE_NEURAL_UNAVAILABLE,
                message=str(exc),
                status=503,
                details={"install_hint": "uv sync --extra neural"},
            ),
        )
    finally:
        _safe_unlink(audio_path)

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
        return api_error_response(
            ApiError(code=CODE_INVALID_NAME, message=str(exc), status=422),
        )
    if not delete_enrollment(normalized_name):
        return api_error_response(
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
                **{metric: _target_band(profile, metric) for metric in profile.target_labels},
                **(
                    {EXPRESSIVENESS_METRIC: dict(_EXPRESSIVENESS_DEFAULT_BAND)}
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
    _expire_jobs()
    try:
        job = _get_job_store().get(job_id)
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message="This job uses an unsupported storage format. Run vocal-analyzer migrate.",
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (OSError, json.JSONDecodeError, ValueError):
        return _job_read_error_response("Failed to read job data.")
    if job is None:
        return api_error_response(
            ApiError(code=CODE_JOB_NOT_FOUND, message="Job not found", status=404),
        )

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
    _expire_jobs()
    try:
        job = _get_job_store().get(job_id)
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message="This job uses an unsupported storage format. Run vocal-analyzer migrate.",
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (OSError, json.JSONDecodeError, ValueError):
        return _job_read_error_response("Failed to read job data.")
    if job is None:
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_FOUND,
                message="Job not found",
                status=404,
            ),
        )

    def _iter_events() -> Iterator[str]:
        subscriber = _event_bus.subscribe(job_id)
        try:
            latest = _get_job_store().get(job_id)
            if latest is None:
                yield _format_sse(
                    "error",
                    {"code": CODE_JOB_NOT_FOUND, "message": "Job not found"},
                )
                return
            yield _format_sse("snapshot", _job_event_payload(latest))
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
                    latest = _get_job_store().get(job_id)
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
            _event_bus.unsubscribe(job_id, subscriber)

    return StreamingResponse(_iter_events(), media_type="text/event-stream")


@router.get("/jobs/{job_id}/audio")
async def get_audio(job_id: str) -> Response:
    """Serve the uploaded audio file back for playback."""
    from fastapi.responses import FileResponse

    _expire_jobs()
    try:
        job = _get_job_store().get(job_id)
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message="This job uses an unsupported storage format. Run vocal-analyzer migrate.",
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (OSError, json.JSONDecodeError, ValueError):
        return _job_read_error_response("Failed to read job data.")
    if job is None:
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_FOUND,
                message="Job not found",
                status=404,
            ),
        )

    audio_path = None if job.audio_path is None else Path(job.audio_path)
    if audio_path is None or not audio_path.exists():
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_NOT_FOUND,
                message="Audio file not found",
                status=404,
            ),
        )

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
    _expire_jobs()
    limit = max(1, min(limit, 200))
    try:
        sessions, next_cursor = _get_job_store().list_session_headlines(
            kind="analyze",
            status="done",
            label_set=True,
            limit=limit,
            cursor=cursor,
        )
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message=(
                    "Saved sessions use an unsupported storage format. Run vocal-analyzer migrate."
                ),
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (ValueError, OSError, json.JSONDecodeError):
        logger.exception("Failed to load saved sessions from JobStore.")
        return api_error_response(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to load saved sessions.",
                status=500,
            ),
        )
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
    profile = _current_effective_profile()
    return JSONResponse(
        {
            "items": items,
            "next_cursor": next_cursor,
            "targets": {
                "pitch": _target_band(profile, PITCH_METRIC),
                "resonance": _target_band(profile, RESONANCE_METRIC),
                "expressiveness": _expressiveness_band(profile),
            },
        }
    )


def _result_with_live_metrics(
    stored: dict[str, Any] | None, session_id: str
) -> dict[str, Any] | None:
    """Re-derive the metric displays of a stored result through the profile
    resolved *now*.

    Classification (gender coding) and target bands are display decisions, not
    facts about the recording — but the result blob bakes them in at analysis
    time, so a Settings change never reached already-saved sessions. Rebuild
    ``metrics`` + ``evidence_status`` from the stored analysis on every read;
    on *any* failure (legacy/malformed payloads, display-pipeline surprises)
    serve the stored blob unchanged rather than failing the session view —
    stale-but-correct displays beat a 500. The broad except is deliberate:
    the failure is logged with the session id and a traceback, and the
    degraded state is the pre-#344 behavior, not data loss.
    """
    if not isinstance(stored, dict):
        return stored
    analysis_payload = stored.get("analysis")
    if not isinstance(analysis_payload, dict):
        return stored
    try:
        result = AnalysisResult.from_dict(analysis_payload)
        effective_profile = _effective_profile_for_result(result)
        metric_displays = build_metric_displays(result, goal_profile=effective_profile)
        refreshed = dict(stored)
        refreshed["metrics"] = [metric_display_to_dict(m) for m in metric_displays]
        refreshed["evidence_status"] = build_evidence_status(metric_displays)
        # Target bands are display state too — refresh them through the live
        # profile so Settings edits reach saved sessions (legacy blobs also
        # gain the field here).
        refreshed["targets"] = {
            "pitch": _target_band(effective_profile, PITCH_METRIC),
            "resonance": _target_band(effective_profile, RESONANCE_METRIC),
            # Same band the session *list* serves: Studio's compare view reads
            # per-session targets, and without this key the expressiveness
            # delta could never say toward/away.
            "expressiveness": _expressiveness_band(effective_profile),
        }
    except Exception:
        # Note: this fallback also withholds the refreshed `targets`, so for
        # legacy blobs the Studio verdict downgrades to its generic sentence
        # — client-side that's indistinguishable from a tracking-only
        # profile, making this log line the only trace.
        logger.warning(
            "Serving session %s's stored metric displays/targets: the stored "
            "analysis would not rebuild through the live profile.",
            session_id,
            exc_info=True,
        )
        return stored
    return refreshed


@router.get("/sessions/{session_id}")
async def get_session(session_id: str) -> JSONResponse:
    """Return one completed analyze job through the session view."""
    try:
        job = _get_job_store().get(session_id)
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message=(
                    "This session uses an unsupported storage format. Run vocal-analyzer migrate."
                ),
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (json.JSONDecodeError, OSError):
        logger.exception("Failed to read session %s.", session_id)
        return api_error_response(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to read session data.",
                status=500,
            ),
        )
    if job is None or job.kind != "analyze" or job.status != "done" or job.label is None:
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session not found",
                status=404,
            ),
        )

    return JSONResponse(
        {
            "id": job.id,
            "label": job.label,
            "timestamp": job.created_at,
            "filename": job.filename,
            "result": _result_with_live_metrics(job.result, job.id),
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

    try:
        job = _get_job_store().get(session_id)
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message=(
                    "This session uses an unsupported storage format. Run vocal-analyzer migrate."
                ),
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (json.JSONDecodeError, OSError):
        logger.exception("Failed to read session %s.", session_id)
        return api_error_response(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to read session data.",
                status=500,
            ),
        )
    if job is None or job.kind != "analyze" or job.status != "done" or job.label is None:
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session not found",
                status=404,
            ),
        )

    audio = Path(job.audio_path) if job.audio_path else None
    if audio is None or not audio.exists():
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_NOT_FOUND,
                message="Session audio not found",
                status=404,
            ),
        )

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
) -> JSONResponse:
    """Re-run analysis on a stored session's audio with new settings."""
    try:
        settings = _settings_from_form(
            pitch_floor=pitch_floor,
            pitch_ceiling=pitch_ceiling,
            formant_mode=formant_mode,
            adaptive_pitch=adaptive_pitch,
            optimize_formant_ceiling=optimize_formant_ceiling,
            model=model,
            backend=backend,
            goal_profile=goal_profile,
            sibilant_method=sibilant_method,
            alignment_backend=alignment_backend,
            alignment_language=alignment_language,
            speaker_similarity_method=speaker_similarity_method,
            speaker_reference=speaker_reference,
        )
        user_config = load_config()
        config = settings.to_analysis_config(
            default_goal_profile=user_config.goal_profile,
        )
        whisper_model = settings.resolved_whisper_model(
            default=user_config.whisper_model,
        )
        whisper_backend = settings.resolved_whisper_backend(
            default=user_config.whisper_backend,
        )
    except ValueError as exc:
        return api_error_response(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            ),
        )

    try:
        session = _get_job_store().get(session_id)
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message=(
                    "This session uses an unsupported storage format. Run vocal-analyzer migrate."
                ),
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (OSError, json.JSONDecodeError, ValueError):
        return _session_read_error_response("Failed to read session data.")
    if (
        session is None
        or session.kind != "analyze"
        or session.status != "done"
        or session.label is None
    ):
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session not found",
                status=404,
            ),
        )

    source_audio = Path(session.audio_path) if session.audio_path else None
    if source_audio is None or not source_audio.exists():
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_NOT_FOUND,
                message="Session audio not found",
                status=404,
            ),
        )

    job_id = str(uuid.uuid4())[:8]
    original_filename = session.filename or source_audio.name
    store = _get_job_store()
    rerun_audio = store.artifact_path(job_id, original_filename)
    rerun_audio.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(source_audio, rerun_audio)
    except OSError:
        logger.exception("Failed to copy session audio for rerun %s.", session_id)
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to prepare session audio for re-analysis.",
                status=500,
            ),
        )

    try:
        store.create(
            Job.new(
                id=job_id,
                input=settings.model_dump(mode="json", exclude_none=True),
                audio_path=str(rerun_audio),
                filename=original_filename,
            )
        )
    except Exception:
        _safe_unlink(rerun_audio)
        logger.exception("Failed to persist rerun job for session %s.", session_id)
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_SAVE_FAILED,
                message="Failed to create re-analysis job.",
                status=500,
            ),
        )

    _executor.submit(
        _run_analysis,
        job_id,
        rerun_audio,
        config,
        whisper_model,
        whisper_backend,
        settings.resolved_alignment_backend(),
        settings.resolved_alignment_language(),
    )

    return JSONResponse({"job_id": job_id})


@router.post("/jobs/{job_id}/analyze")
async def analyze_held_job(job_id: str) -> JSONResponse:
    """Submit analysis for a held realtime take — the Save decision.

    The realtime stop already finalized the WAV and stored the analysis
    settings on the held job, so this is a pure go-signal: flip the job to
    queued and hand it to the executor. Discard is the existing
    ``DELETE /sessions/{id}``.
    """
    _expire_jobs()  # a stale hold should read as deleted here, not flip later
    try:
        job = _get_job_store().get(job_id)
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message=(
                    "This job uses an unsupported storage format. Run vocal-analyzer migrate."
                ),
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (OSError, json.JSONDecodeError, ValueError):
        logger.exception("Failed to read held job %s.", job_id)
        return api_error_response(
            ApiError(
                code=CODE_JOB_READ_FAILED,
                message="Failed to read job data.",
                status=500,
            ),
        )
    if job is None or job.kind != "analyze":
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_FOUND,
                message="Job not found",
                status=404,
            ),
        )
    if job.status != "held":
        # The status rides in details so the client can tell "already
        # submitted — proceed" (queued/analyzing/done) from anything else.
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_HELD,
                message="Job is not held for a save decision.",
                status=409,
                details={"status": job.status},
            ),
        )
    audio_path = Path(job.audio_path) if job.audio_path else None
    if audio_path is None or not audio_path.exists():
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_NOT_FOUND,
                message="Held audio not found",
                status=404,
            ),
        )

    try:
        settings = AnalysisSettings(**job.input)
        user_config = load_config()
        config = settings.to_analysis_config(
            default_goal_profile=user_config.goal_profile,
        )
        whisper_model = settings.resolved_whisper_model(
            default=user_config.whisper_model,
        )
        whisper_backend = settings.resolved_whisper_backend(
            default=user_config.whisper_backend,
        )
    except (TypeError, ValueError, ValidationError):
        logger.exception("Held job %s carries unusable analysis settings.", job_id)
        return api_error_response(
            ApiError(
                code=CODE_JOB_READ_FAILED,
                message="Held job settings could not be restored.",
                status=500,
            ),
        )

    # The transition IS the gate: two concurrent Saves both read `held`
    # above, but only one wins this status-guarded flip — the loser answers
    # from the job's actual state instead of double-submitting the executor.
    transitioned = _get_job_store().transition(
        job_id,
        from_status="held",
        status="queued",
        phase="queued",
        message="Queued for analysis",
    )
    if transitioned is None:
        current = _get_job_store().get(job_id)
        if current is None:
            return api_error_response(
                ApiError(
                    code=CODE_JOB_NOT_FOUND,
                    message="Job not found",
                    status=404,
                ),
            )
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_HELD,
                message="Job is not held for a save decision.",
                status=409,
                details={"status": current.status},
            ),
        )
    _executor.submit(
        _run_analysis,
        job_id,
        audio_path,
        config,
        whisper_model,
        whisper_backend,
        settings.resolved_alignment_backend(),
        settings.resolved_alignment_language(),
    )
    return JSONResponse({"job_id": job_id}, status_code=202)


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str) -> Response:
    """Remove a saved session job and its persisted artifacts."""
    try:
        session = _get_job_store().get(session_id)
    except JobSchemaError as exc:
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message=(
                    "This session uses an unsupported storage format. Run vocal-analyzer migrate."
                ),
                status=422,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (OSError, json.JSONDecodeError, ValueError):
        return _session_read_error_response("Failed to read session data.")
    # Deletable: a saved session (done + labeled) or a held realtime take the
    # user discarded before saving. A held job has no worker touching it, so
    # the delete cannot race an in-flight analysis.
    is_session = session is not None and session.status == "done" and session.label is not None
    is_held = session is not None and session.status == "held"
    if session is None or session.kind != "analyze" or not (is_session or is_held):
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session not found",
                status=404,
            ),
        )

    try:
        _get_job_store().delete(session.id)
    except OSError:
        logger.exception(
            "Removed job row for %s but failed to remove session artifacts.",
            session.id,
        )
        return api_error_response(
            ApiError(
                code=CODE_SESSION_DELETE_FAILED,
                message="Session record removed but on-disk artifacts "
                "could not be cleaned; manual cleanup may be needed.",
                status=500,
            ),
        )
    return Response(status_code=204)
