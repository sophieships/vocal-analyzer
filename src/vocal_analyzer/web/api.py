"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import atexit
import json
import logging
import mimetypes
import queue
import shutil
import tempfile
import time
import uuid
from collections.abc import AsyncIterator, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import APIRouter, Form, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from starlette.responses import Response

from vocal_analyzer.cli.config import load_config, persist_config_update
from vocal_analyzer.cli.enrollment_cmd import (
    EnrollmentModelMissingError,
    NeuralUnavailableError,
    enroll_from_audio,
)
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    AnalysisResult,
    analyze_sound,
)
from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
)
from vocal_analyzer.engine.timeline import extract_timeline
from vocal_analyzer.engine.transcription import SUPPORTED_MODELS
from vocal_analyzer.models.profiles import (
    BUILTIN_PROFILES,
    DEFAULT_PROFILE_KEY,
)
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    MetricRanges,
)
from vocal_analyzer.models.session import Session
from vocal_analyzer.models.session import (
    UnsupportedSchemaVersionError as SessionSchemaError,
)
from vocal_analyzer.storage import web_sessions
from vocal_analyzer.storage.enrollments import (
    delete_enrollment,
    list_enrollments,
    sanitize_name,
)
from vocal_analyzer.storage.jobs import Job, JobStore
from vocal_analyzer.storage.json_storage import JsonStorage
from vocal_analyzer.storage.web_sessions import (
    UnsupportedSchemaVersionError as WebSessionSchemaError,
)
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import (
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
from vocal_analyzer.web.dto.reference import ReferenceList, ReferenceView
from vocal_analyzer.web.errors import (
    CODE_AUDIO_NOT_FOUND,
    CODE_AUDIO_SAVE_FAILED,
    CODE_CONFIG_VALIDATION,
    CODE_INVALID_NAME,
    CODE_JOB_NOT_COMPLETE,
    CODE_JOB_NOT_FOUND,
    CODE_NEURAL_UNAVAILABLE,
    CODE_NO_FILE_PROVIDED,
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

router = APIRouter()
logger = logging.getLogger(__name__)

# In-memory job store — sufficient for single-user local use.
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = Lock()
_executor = ThreadPoolExecutor(max_workers=2)
_event_bus = JobEventBus()
_job_store: JobStore | None = None
_upload_dir = Path(tempfile.mkdtemp(prefix="vocal-analyzer-"))
UPLOAD_SIZE_LIMIT_BYTES = 500 * 1024 * 1024
UPLOAD_READ_CHUNK_BYTES = 1024 * 1024
JOB_TTL_SECONDS = 60 * 60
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
        "onnxruntime",
    }
)
FRONTEND_RANGES: dict[str, MetricRanges] = {
    "pitch": PITCH_RANGES,
    "formant_dispersion": FORMANT_DISPERSION_RANGES,
}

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
    goal_profile: str | None,
    sibilant_method: str | None,
    speaker_similarity_method: str | None,
    speaker_reference: str | None,
) -> AnalysisSettings:
    """Build an AnalysisSettings from sidebar form fields.

    ``ValidationError`` is normalised to ``ValueError`` so the route
    handler can convert it into a ``CODE_VALIDATION_FAILED`` envelope
    without leaking pydantic internals into the wire format.
    """
    try:
        return AnalysisSettings(
            pitch_floor=pitch_floor,
            pitch_ceiling=pitch_ceiling,
            formant_mode=formant_mode,
            adaptive_pitch=adaptive_pitch,
            optimize_formant_ceiling=optimize_formant_ceiling,
            model=model,
            goal_profile=goal_profile,
            sibilant_method=sibilant_method,
            speaker_similarity_method=speaker_similarity_method,
            speaker_reference=speaker_reference,
        )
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


def _mark_job_terminal(job_id: str, *, status: str, error: str | None = None) -> None:
    """Record a terminal job state and completion timestamp."""
    _update_job(
        job_id,
        status=status,
        error=error,
        completed_at=time.time(),
    )


def _job_event_payload(job: dict[str, Any]) -> dict[str, Any]:
    status = str(job.get("status") or "queued")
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
        "message": job.get("progress") or status,
        "filename": job.get("filename"),
    }


def _publish_job_update(job_id: str, job: dict[str, Any]) -> None:
    status = job.get("status")
    if status == "done":
        _event_bus.publish(job_id, JobEvent("done", {"job_id": job_id}))
    elif status == "error":
        _event_bus.publish(
            job_id,
            JobEvent(
                "error",
                {
                    "code": CODE_JOB_NOT_COMPLETE,
                    "message": job.get("error") or "Analysis failed",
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
    """Atomically update a job record if it still exists.

    Every call bumps ``last_heartbeat`` unless the caller supplies one
    explicitly — any mutation is evidence the worker is making progress,
    which is what the watchdog relies on. Tests that need to simulate a
    frozen worker can pass ``last_heartbeat=<old>`` to opt out.
    """
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            return False
        fields.setdefault("last_heartbeat", time.time())
        job.update(fields)
        snapshot = job.copy()
    _persist_job_snapshot(job_id, snapshot)
    _publish_job_update(job_id, snapshot)
    return True


def _persist_job_snapshot(job_id: str, job: dict[str, Any]) -> None:
    try:
        error = (
            {"code": CODE_JOB_NOT_COMPLETE, "message": job.get("error")}
            if job.get("error")
            else None
        )
        _get_job_store().update(
            job_id,
            status=job.get("status", "queued"),
            phase=job.get("status", "queued"),
            message=job.get("progress"),
            result=job.get("result"),
            error=error,
            label=job.get("filename") if job.get("status") == "done" else None,
        )
    except Exception:
        logger.exception("Failed to persist job snapshot for %s.", job_id)


def _get_job_snapshot(job_id: str) -> dict[str, Any] | None:
    """Return a shallow copy of one job for consistent route reads."""
    with _jobs_lock:
        job = _jobs.get(job_id)
        return None if job is None else job.copy()


def _watchdog_check(now: float | None = None) -> None:
    """Flip non-terminal jobs with stale heartbeats to ``error``.

    Check-and-flip happens in one critical section. If it were split
    into collect-under-lock / mark-outside-lock, a worker that finished
    between the two could land ``done`` first and then have it
    overwritten with ``error``, silently dropping a legitimate result.
    Holding the lock across the write is cheap — the work is a dict
    mutation.
    """
    current_time = now if now is not None else time.time()
    cutoff = current_time - WATCHDOG_TIMEOUT_SECONDS
    flipped_job_ids: list[str] = []

    with _jobs_lock:
        for job_id, job in _jobs.items():
            if job.get("status") in TERMINAL_JOB_STATUSES:
                continue
            last_heartbeat = job.get("last_heartbeat")
            if last_heartbeat is None:
                # Every creation path sets this. Missing it means a new
                # path was added that forgot to — shout so it doesn't
                # silently disable the watchdog for that job.
                logger.warning(
                    "Watchdog: job %s has no last_heartbeat; skipping "
                    "(likely a creation path missing the field).",
                    job_id,
                )
                continue
            if last_heartbeat <= cutoff:
                job["status"] = "error"
                job["error"] = WATCHDOG_STUCK_ERROR_MESSAGE
                job["completed_at"] = current_time
                job["last_heartbeat"] = current_time
                flipped_job_ids.append(job_id)

    for job_id in flipped_job_ids:
        logger.error(
            "Watchdog: job %s had no heartbeat for >%ds — marked errored.",
            job_id,
            WATCHDOG_TIMEOUT_SECONDS,
        )


def _expire_jobs(now: float | None = None) -> None:
    """Remove old terminal jobs and their uploaded audio files."""
    _watchdog_check(now=now)

    cutoff = (now if now is not None else time.time()) - JOB_TTL_SECONDS
    expired_paths: list[Path] = []

    with _jobs_lock:
        expired_job_ids = [
            job_id
            for job_id, job in _jobs.items()
            if job.get("status") in TERMINAL_JOB_STATUSES
            and (job.get("completed_at") or 0) <= cutoff
        ]
        for job_id in expired_job_ids:
            job = _jobs.pop(job_id)
            audio_path = job.get("audio_path")
            if audio_path:
                expired_paths.append(Path(audio_path))

    _safe_unlink_paths(expired_paths)


def shutdown_resources() -> None:
    """Clean up executor threads and temporary upload artifacts."""
    _executor.shutdown(wait=False, cancel_futures=True)

    with _jobs_lock:
        audio_paths = [
            Path(job["audio_path"])
            for job in _jobs.values()
            if job.get("audio_path")
        ]
        _jobs.clear()

    _safe_unlink_paths(audio_paths)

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


atexit.register(shutdown_resources)


def _persist_web_session(
    result: AnalysisResult,
    web_result_blob: dict[str, Any],
    audio_path: Path,
    original_filename: str,
) -> str | None:
    """Best-effort persist of a completed web analysis as a durable session."""
    try:
        session = Session.from_result(result)
        session.file_path = original_filename

        web_sessions.write_web_session(
            session.id, audio_path, original_filename, web_result_blob,
        )
        storage = JsonStorage()
        storage.save_session(session)
        web_sessions.enforce_retention(storage, max_web_sessions=50)
        logger.info("Persisted web session %s for %s.", session.id[:8], original_filename)
        return session.id
    except Exception:
        logger.exception("Failed to persist web session (non-fatal).")
        return None


def _run_analysis(
    job_id: str,
    audio_path: Path,
    config: AnalysisConfig | None = None,
    whisper_model: str | None = None,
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

            effective_model = whisper_model or load_config().whisper_model
            transcript = transcribe_audio(audio_path, model_name=effective_model)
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
                        "Transcription failed, so these results do not "
                        "include transcript data."
                    ),
                }
        except Exception:
            logger.exception("Transcription failed during web analysis for job %s.", job_id)
            transcript_status = {
                "state": "error",
                "message": (
                    "Transcription failed, so these results do not "
                    "include transcript data."
                ),
            }

        if not _update_job(
            job_id,
            status="analyzing",
            progress="Extracting pitch, formants, HNR...",
        ):
            return
        result = analyze_sound(
            sound,
            config=config,
            file_path=str(audio_path),
            transcript_segments=transcript.segments if transcript is not None else None,
        )
        analysis_payload = result.to_dict()
        selected_formant_ceiling = result.formants.formant_ceiling_hz
        pitch_median = result.pitch.median

        if not _update_job(job_id, progress="Building timeline data..."):
            return
        effective_floor = (
            result.pitch.effective_floor_hz
            if result.pitch.effective_floor_hz is not None
            else config.pitch_floor
        )
        effective_ceiling = (
            result.pitch.effective_ceiling_hz
            if result.pitch.effective_ceiling_hz is not None
            else config.pitch_ceiling
        )
        timeline = extract_timeline(
            sound,
            pitch_floor=effective_floor,
            pitch_ceiling=effective_ceiling,
            max_formant=selected_formant_ceiling,
            pitch_median_hz=pitch_median,
        )

        # Attach segment-level formants + timeline word segments now
        # that analysis is done. Guarded by the voiced_times
        # rehydration-landmine check (#83) because extract_segment_formants
        # dereferences it directly.
        transcript_data = None
        if transcript is not None:
            if result.voiced_times is None:
                logger.error(
                    "Rehydration landmine hit for job %s: AnalysisResult.voiced_times "
                    "sidecar is missing on a live analysis result. This indicates a "
                    "bug in the analyzer pipeline — voiced_times should always be "
                    "populated by extract_pitch during fresh analysis.",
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
                    from vocal_analyzer.models.timeline import WordSegment

                    vowel_formants = extract_segment_formants(
                        sound,
                        transcript.segments,
                        result.voiced_times,
                        max_formant=selected_formant_ceiling,
                        pitch_median_hz=pitch_median,
                    )
                    transcript.vowel_formants = vowel_formants
                    transcript_data = transcript.to_dict()

                    timeline.word_segments = [
                        WordSegment(text=seg.text, start=seg.start, end=seg.end)
                        for seg in transcript.segments
                    ]
                except Exception:
                    logger.exception(
                        "Segment-formant extraction failed during web analysis "
                        "for job %s.",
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
        metric_displays = build_metric_displays(result)
        summary = generate_summary(result)

        # Render vowel charts server-side via the shared visualizations
        # module so the dashboard mirrors the standalone HTML report.
        vowel_space_svg = render_vowel_space_svg(result) or None
        vowel_bars_svg = render_vowel_bars_svg(result) or None

        # Build ranges info for the frontend
        ranges_data = {
            name: _serialize_range(rng)
            for name, rng in FRONTEND_RANGES.items()
        }

        web_result_blob = {
            "analysis": analysis_payload,
            "timeline": timeline.to_dict(),
            "transcript": transcript_data,
            "transcript_status": transcript_status,
            "metrics": [metric_display_to_dict(m) for m in metric_displays],
            "metric_evidence": {
                name: evidence.to_dict()
                for name, evidence in result.metric_evidence.items()
            },
            "summary": summary,
            "ranges": ranges_data,
            "vowel_space_svg": vowel_space_svg,
            "vowel_bars_svg": vowel_bars_svg,
        }

        if not _update_job(job_id, result=web_result_blob, progress="Complete"):
            return
        _mark_job_terminal(job_id, status="done")

        job_snapshot = _get_job_snapshot(job_id)
        if job_snapshot:
            _persist_web_session(
                result,
                web_result_blob,
                audio_path,
                job_snapshot.get("filename", audio_path.name),
            )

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
    return JSONResponse(
        {key: f"/docs/{ref}" for key, ref in METRIC_DOCS.items()}
    )


@router.post("/upload")
async def upload_audio(
    file: UploadFile,
    pitch_floor: float | None = Form(default=None),
    pitch_ceiling: float | None = Form(default=None),
    formant_mode: str | None = Form(default=None),
    adaptive_pitch: str | None = Form(default=None),
    optimize_formant_ceiling: str | None = Form(default=None),
    model: str | None = Form(default=None),
    goal_profile: str | None = Form(default=None),
    sibilant_method: str | None = Form(default=None),
    speaker_similarity_method: str | None = Form(default=None),
    speaker_reference: str | None = Form(default=None),
) -> JSONResponse:
    """Accept an audio file upload + optional analysis settings.

    Settings come from the dashboard sidebar form as multipart fields and
    flow into ``AnalysisConfig`` overrides. Omitted fields keep their
    dataclass defaults so legacy clients (and the existing test fixtures)
    continue to work without sending any settings.
    """
    _expire_jobs()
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
            goal_profile=goal_profile,
            sibilant_method=sibilant_method,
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
    audio_path = _upload_dir / f"{job_id}_{filename}"
    bytes_written = 0
    upload_too_large = False

    try:
        with audio_path.open("wb") as handle:
            async for chunk in _iter_upload_chunks(file):
                bytes_written += len(chunk)
                if bytes_written > UPLOAD_SIZE_LIMIT_BYTES:
                    upload_too_large = True
                    break
                handle.write(chunk)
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

    with _jobs_lock:
        _jobs[job_id] = {
            "status": "queued",
            "progress": "Queued for analysis",
            "filename": filename,
            "audio_path": str(audio_path),
            "result": None,
            "error": None,
            "completed_at": None,
            "last_heartbeat": time.time(),
        }
    _get_job_store().create(
        Job.new(
            id=job_id,
            input=settings.model_dump(mode="json", exclude_none=True),
            audio_path=str(audio_path),
            filename=filename,
        )
    )

    _executor.submit(_run_analysis, job_id, audio_path, config, whisper_model)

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
        supported_models=tuple(SUPPORTED_MODELS),
        goal_profile=config.goal_profile,
    )
    return JSONResponse(view.model_dump(mode="json"))


@router.put("/config")
async def update_config(update: ConfigUpdate) -> JSONResponse:
    """Persist user defaults shared by the CLI and dashboard."""
    try:
        config = persist_config_update(
            whisper_model=update.whisper_model,
            goal_profile=update.goal_profile,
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
        supported_models=tuple(SUPPORTED_MODELS),
        goal_profile=config.goal_profile,
    )
    return JSONResponse(view.model_dump(mode="json"))


@router.get("/speaker-references")
async def get_speaker_references() -> JSONResponse:
    """List enrolled speaker references for the analyze form.

    The web UI reads this to populate the optional reference selector.
    v1 does not accept enrollment uploads via the web; enrollment
    stays a deliberate CLI action. An empty list means the selector
    stays hidden in the UI.
    """
    return await list_references()


@router.get("/references")
async def list_references() -> JSONResponse:
    """List enrolled speaker references."""
    payload = ReferenceList(
        references=tuple(
            ReferenceView.from_enrollment(enrollment)
            for enrollment in list_enrollments()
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
        with audio_path.open("wb") as handle:
            async for chunk in _iter_upload_chunks(file):
                handle.write(chunk)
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
async def delete_reference(name: str):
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
        }
        for profile in BUILTIN_PROFILES.values()
    ]
    return JSONResponse({
        "profiles": profiles,
        "default_profile": DEFAULT_PROFILE_KEY,
    })


@router.get("/status/{job_id}")
async def get_status(job_id: str) -> JSONResponse:
    """Poll analysis job status.

    Note: the ``error`` field on this response is the worker's terminal
    error string, not the structured-envelope ``error`` alias. They
    share a key by historical accident; do not collapse them.
    """
    _expire_jobs()
    job = _get_job_snapshot(job_id)
    if not job:
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_FOUND,
                message="Job not found",
                status=404,
            ),
        )

    return JSONResponse({
        "status": job["status"],
        "progress": job["progress"],
        "filename": job["filename"],
        "error": job.get("error"),
    })


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: str):
    """Stream job progress events to the dashboard via Server-Sent Events."""
    _expire_jobs()
    job = _get_job_snapshot(job_id)
    if not job:
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_FOUND,
                message="Job not found",
                status=404,
            ),
        )

    def _iter_events():
        yield _format_sse("snapshot", _job_event_payload(job))
        if job.get("status") == "done":
            yield _format_sse("done", {"job_id": job_id})
            return
        if job.get("status") == "error":
            yield _format_sse(
                "error",
                {
                    "code": CODE_JOB_NOT_COMPLETE,
                    "message": job.get("error") or "Analysis failed",
                },
            )
            return

        subscriber = _event_bus.subscribe(job_id)
        try:
            while True:
                try:
                    event = subscriber.get(timeout=15)
                except queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                yield _format_sse(event.type, event.data)
                if event.type in {"done", "error"}:
                    return
        finally:
            _event_bus.unsubscribe(job_id, subscriber)

    return StreamingResponse(_iter_events(), media_type="text/event-stream")


@router.get("/result/{job_id}")
async def get_result(job_id: str) -> JSONResponse:
    """Get full analysis results for a completed job."""
    _expire_jobs()
    job = _get_job_snapshot(job_id)
    if not job:
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_FOUND,
                message="Job not found",
                status=404,
            ),
        )

    if job["status"] != "done":
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_COMPLETE,
                message=f"Job not complete (status: {job['status']})",
                status=409,
                details={"status": job["status"]},
            ),
        )

    return JSONResponse(job["result"])


@router.get("/audio/{job_id}")
async def get_audio(job_id: str):
    """Serve the uploaded audio file back for playback."""
    from fastapi.responses import FileResponse

    _expire_jobs()
    job = _get_job_snapshot(job_id)
    if not job:
        return api_error_response(
            ApiError(
                code=CODE_JOB_NOT_FOUND,
                message="Job not found",
                status=404,
            ),
        )

    audio_path = Path(job["audio_path"])
    if not audio_path.exists():
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_NOT_FOUND,
                message="Audio file not found",
                status=404,
            ),
        )

    media_type = mimetypes.guess_type(job["filename"])[0] or "application/octet-stream"
    return FileResponse(audio_path, media_type=media_type, filename=job["filename"])


@router.get("/sessions")
async def list_sessions() -> JSONResponse:
    """List saved analysis sessions."""
    _expire_jobs()

    try:
        storage = JsonStorage()
        sessions = storage.list_sessions()
        web_ids = web_sessions.list_web_session_ids()
    except SessionSchemaError as exc:
        logger.exception("history.json carries an unsupported schema_version.")
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message="Saved sessions use a newer storage format than this build supports.",
                status=500,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    except (json.JSONDecodeError, OSError):
        logger.exception("Failed to load saved sessions.")
        return api_error_response(
            ApiError(
                code=CODE_SESSION_READ_FAILED,
                message="Failed to load saved sessions.",
                status=500,
            ),
        )
    web_only = [s for s in sessions if s.id in web_ids][:50]
    return JSONResponse([
        {
            "id": s.id,
            "label": s.label,
            "timestamp": s.timestamp,
            "filename": Path(s.file_path).name if s.file_path else None,
        }
        for s in web_only
    ])


@router.get("/sessions/{session_id}")
async def get_session(session_id: str) -> JSONResponse:
    """Return the full stored web result blob for a past session."""
    try:
        storage = JsonStorage()
        session = storage.get_session(session_id)
    except SessionSchemaError as exc:
        logger.exception("history.json carries an unsupported schema_version.")
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message="This session uses a newer storage format than this build supports.",
                status=500,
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
    if session is None:
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session not found",
                status=404,
            ),
        )

    try:
        blob = web_sessions.read_web_result(session.id)
    except WebSessionSchemaError as exc:
        logger.exception("web_result.json carries an unsupported schema_version.")
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message="This session uses a newer storage format than this build supports.",
                status=500,
                details={"found": exc.found, "expected": exc.expected},
            ),
        )
    if blob is None:
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session result data not found",
                status=404,
            ),
        )

    return JSONResponse({
        "id": session.id,
        "label": session.label,
        "timestamp": session.timestamp,
        "filename": Path(session.file_path).name if session.file_path else None,
        "result": blob,
    })


@router.get("/sessions/{session_id}/audio")
async def get_session_audio(session_id: str):
    """Serve the persisted audio file for a saved session."""
    from fastapi.responses import FileResponse

    try:
        storage = JsonStorage()
        session = storage.get_session(session_id)
    except SessionSchemaError as exc:
        logger.exception("history.json carries an unsupported schema_version.")
        return api_error_response(
            ApiError(
                code=CODE_SCHEMA_UNSUPPORTED,
                message="This session uses a newer storage format than this build supports.",
                status=500,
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
    if session is None:
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session not found",
                status=404,
            ),
        )

    audio = web_sessions.audio_path_for(session.id)
    if audio is None or not audio.exists():
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_NOT_FOUND,
                message="Session audio not found",
                status=404,
            ),
        )

    filename = Path(session.file_path).name if session.file_path else audio.name
    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return FileResponse(audio, media_type=media_type, filename=filename)


@router.post("/sessions/{session_id}/rerun")
async def rerun_session(
    session_id: str,
    pitch_floor: float | None = Form(default=None),
    pitch_ceiling: float | None = Form(default=None),
    formant_mode: str | None = Form(default=None),
    adaptive_pitch: str | None = Form(default=None),
    optimize_formant_ceiling: str | None = Form(default=None),
    model: str | None = Form(default=None),
    goal_profile: str | None = Form(default=None),
    sibilant_method: str | None = Form(default=None),
    speaker_similarity_method: str | None = Form(default=None),
    speaker_reference: str | None = Form(default=None),
) -> JSONResponse:
    """Re-run analysis on a stored session's audio with new settings."""
    _expire_jobs()

    try:
        settings = _settings_from_form(
            pitch_floor=pitch_floor,
            pitch_ceiling=pitch_ceiling,
            formant_mode=formant_mode,
            adaptive_pitch=adaptive_pitch,
            optimize_formant_ceiling=optimize_formant_ceiling,
            model=model,
            goal_profile=goal_profile,
            sibilant_method=sibilant_method,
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
    except ValueError as exc:
        return api_error_response(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=str(exc),
                status=422,
            ),
        )

    storage = JsonStorage()
    session = storage.get_session(session_id)
    if session is None:
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session not found",
                status=404,
            ),
        )

    source_audio = web_sessions.audio_path_for(session.id)
    if source_audio is None or not source_audio.exists():
        return api_error_response(
            ApiError(
                code=CODE_AUDIO_NOT_FOUND,
                message="Session audio not found",
                status=404,
            ),
        )

    job_id = str(uuid.uuid4())[:8]
    original_filename = Path(session.file_path).name if session.file_path else source_audio.name
    rerun_audio = _upload_dir / f"{job_id}_{original_filename}"
    shutil.copy2(source_audio, rerun_audio)

    with _jobs_lock:
        _jobs[job_id] = {
            "status": "queued",
            "progress": "Queued for re-analysis",
            "filename": original_filename,
            "audio_path": str(rerun_audio),
            "result": None,
            "error": None,
            "completed_at": None,
            "last_heartbeat": time.time(),
        }
    _get_job_store().create(
        Job.new(
            id=job_id,
            input=settings.model_dump(mode="json", exclude_none=True),
            audio_path=str(rerun_audio),
            filename=original_filename,
        )
    )

    _executor.submit(_run_analysis, job_id, rerun_audio, config, whisper_model)

    return JSONResponse({"job_id": job_id})


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """Remove a saved session and its persisted audio/result files.

    The history-row delete runs first so the user-visible "session
    exists" signal disappears even if filesystem cleanup fails. A
    leftover ``sessions/<id>/`` directory becomes a known orphan
    (eventually pruned by retention) instead of a ghost session that
    keeps showing up in the list and refuses to load.
    """
    storage = JsonStorage()
    session = storage.get_session(session_id)
    if session is None:
        return api_error_response(
            ApiError(
                code=CODE_SESSION_NOT_FOUND,
                message="Session not found",
                status=404,
            ),
        )

    storage.delete_session(session.id)
    try:
        web_sessions.delete_web_session_dir(session.id)
    except OSError:
        # The history row is already gone, so the user sees the session
        # disappear from the list. Log loudly so the orphan directory
        # is observable; surface the failure to the client so it can
        # show "session deleted, but disk cleanup failed" if it wants.
        logger.exception(
            "Removed history row for %s but failed to remove session "
            "directory; will be reaped by retention.",
            session.id,
        )
        return api_error_response(
            ApiError(
                code=CODE_SESSION_DELETE_FAILED,
                message="Session record removed but on-disk artifacts "
                "could not be cleaned; they will be evicted by retention.",
                status=500,
            ),
        )
    return Response(status_code=204)
