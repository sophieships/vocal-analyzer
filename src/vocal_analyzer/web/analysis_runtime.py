"""Native job scheduling, inference, event transport, and report persistence."""

from __future__ import annotations

import atexit
import logging
import shutil
import uuid
from collections.abc import Callable
from concurrent.futures import Executor, ThreadPoolExecutor
from contextlib import nullcontext
from contextvars import ContextVar, copy_context
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ParamSpec, Unpack

from starlette.types import ASGIApp, Receive, Scope, Send

from vocal_analyzer.config import load_config
from vocal_analyzer.engine.alignment import DEFAULT_ALIGNMENT_LANGUAGE
from vocal_analyzer.engine.analyzer import AnalysisConfig, AnalysisWorkspace, SpeakerEmbeddingData
from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
)
from vocal_analyzer.models.edited_transcript import EditedTranscript
from vocal_analyzer.models.results import SpeakerSimilarityResult
from vocal_analyzer.models.transcription import TranscriptResult
from vocal_analyzer.native_inference import (
    try_compute_speaker_embedding,
    try_compute_speaker_similarity,
)
from vocal_analyzer.pipeline import PipelineCancelledError
from vocal_analyzer.storage import job_storage
from vocal_analyzer.storage.atomic import locked_file
from vocal_analyzer.storage.job_rows import Job, JobFieldUpdate, JobStatus
from vocal_analyzer.storage.job_rows import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import uploads
from vocal_analyzer.web.analysis_workers import resolve_analysis_workers
from vocal_analyzer.web.audio_policy import require_audio_suffix
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.errors import (
    CODE_AUDIO_NOT_FOUND,
    CODE_JOB_NOT_COMPLETE,
)
from vocal_analyzer.web.events import JobEvent, JobEventBus
from vocal_analyzer.web.report_stage import run_report_stage
from vocal_analyzer.web.rerun_completion import replace_rerun_source
from vocal_analyzer.web.session_embedding_sidecar import save_job_session_embedding
from vocal_analyzer.web.transcription_step import transcribe_for_analysis

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=resolve_analysis_workers())
_event_bus = JobEventBus()
_job_store: JobStore | None = None
# The (job id, attempt) pairs this process has handed to the executor and whose
# worker has not returned. A queued row outside it has no worker coming, so the
# watchdog may error it; a restart starts empty and reconcile errors those rows.
_submitted_attempts: set[tuple[str, int]] = set()


@dataclass(frozen=True)
class _AnalysisResources:
    job_store: JobStore | None
    executor: Executor | None


_app_resources: ContextVar[_AnalysisResources | None] = ContextVar(
    "analysis_app_resources", default=None
)


class AnalysisResourcesMiddleware:
    """Bind the app's analysis dependencies for requests and lifespan work."""

    def __init__(
        self, app: ASGIApp, *, job_store: JobStore | None, executor: Executor | None
    ) -> None:
        self.app = app
        self.resources = (
            _AnalysisResources(job_store, executor)
            if job_store is not None or executor is not None
            else None
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        token = _app_resources.set(self.resources)
        try:
            await self.app(scope, receive, send)
        finally:
            _app_resources.reset(token)


def _mark_job_terminal(job_id: str, *, expect: tuple[JobStatus, int], to: JobStatus,
                       error: str | None = None, result: dict[str, Any] | None = None) -> bool:
    fields: JobFieldUpdate = {
        "error": None if error is None else {"code": CODE_JOB_NOT_COMPLETE, "message": error},
    }
    if result is not None:
        fields["result"], fields["message"] = result, "Complete"
    return _update_job(job_id, expect=expect, to=to, **fields)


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


def _configured_job_store() -> JobStore | None:
    resources = _app_resources.get()
    if resources is not None and resources.job_store is not None:
        return resources.job_store
    return _job_store


def _get_job_store() -> JobStore:
    global _job_store
    store = _configured_job_store()
    if store is None:
        store = _job_store = JobStore()
    return store


def job_store_root() -> Path:
    """The data root of :func:`_get_job_store`, found without opening its database."""
    store = _configured_job_store()
    return store.root if store is not None else job_storage.DEFAULT_ROOT


def _update_job(
    job_id: str, *, expect: tuple[JobStatus, int], to: JobStatus,
    **fields: Unpack[JobFieldUpdate],
) -> bool:
    """Move a durable job from ``expect`` to ``to``; False when the row moved on or is gone."""
    try:
        updated = _get_job_store().advance(job_id, expect=expect, to=to, **fields)
    except (JobSchemaError, ValueError):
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


def shutdown_resources() -> None:
    """Clean up executor threads and temporary upload artifacts."""
    _executor.shutdown(wait=False, cancel_futures=True)
    uploads.remove_upload_dir()


@dataclass(frozen=True)
class _AnalysisPlan:
    """Everything a worker needs for one analysis run, resolved once.

    Bundles the ``AnalysisConfig`` plus the whisper/alignment resolution
    that every submit path (upload, rerun, held save, realtime finalize)
    would otherwise re-derive inline from the same settings + persisted config.
    """

    config: AnalysisConfig
    whisper_model: str
    whisper_backend: str
    alignment_backend: str
    alignment_language: str
    # A rerun keeps the original session's input hash (ADR 0004).
    rerun_of: str | None = None
    input_sha256: str | None = None
    # A rerun with transcript_source "edited" runs with the person's words instead of
    # Whisper's.
    edited_transcript: EditedTranscript | None = None


def _plan_analysis(settings: AnalysisSettings) -> _AnalysisPlan:
    """Resolve sidebar settings against the persisted user config.

    Propagates ``ValueError`` (e.g. a pitch window inverted against the
    dataclass defaults) so each caller keeps its own mapping — 422 for
    fresh form input, 500 for settings restored from a held job.
    """
    user_config = load_config()
    return _AnalysisPlan(
        config=settings.to_analysis_config(
            default_goal_profile=user_config.goal_profile,
        ),
        whisper_model=settings.resolved_whisper_model(
            default=user_config.whisper_model,
        ),
        whisper_backend=settings.resolved_whisper_backend(
            default=user_config.whisper_backend,
        ),
        alignment_backend=settings.resolved_alignment_backend(),
        alignment_language=settings.resolved_alignment_language(),
    )


_WorkerArgs = ParamSpec("_WorkerArgs")


def _bind_worker_context(worker: Callable[_WorkerArgs, None]) -> Callable[_WorkerArgs, None]:
    """Carry the app's resources across the executor's thread boundary."""
    context = copy_context()

    def run(*args: _WorkerArgs.args, **kwargs: _WorkerArgs.kwargs) -> None:
        context.run(worker, *args, **kwargs)

    return run


def _submit_analysis(
    job_id: str, audio_path: Path, plan: _AnalysisPlan, /, *, expect: tuple[JobStatus, int],
    **fields: Unpack[JobFieldUpdate],
) -> Job | None:
    """Queue the job at ``expect`` under a new attempt and hand it to the analysis executor.

    Returns the queued job, or None when the job moved on or is gone.
    """
    cleared: JobFieldUpdate = {"error": None, "speaker_vector_error": None, **fields}
    job = _get_job_store().advance(
        job_id, expect=expect, to="queued", bump_attempt=True, **cleared
    )
    if job is None:
        return None
    resources = _app_resources.get()
    executor: Executor = _executor
    run_analysis = _run_analysis
    if resources is not None:
        if resources.executor is not None:
            executor = resources.executor
        run_analysis = _bind_worker_context(_run_analysis)
    _submitted_attempts.add((job_id, job.attempt))
    try:
        executor.submit(
            run_analysis, job_id, audio_path, plan.config, plan.whisper_model,
            plan.whisper_backend, plan.alignment_backend, plan.alignment_language,
            attempt=job.attempt, rerun_of=plan.rerun_of, input_sha256=plan.input_sha256,
            edited_transcript=plan.edited_transcript,
        )
    except Exception as exc:
        _submitted_attempts.discard((job_id, job.attempt))
        _mark_job_terminal(job_id, expect=("queued", job.attempt), to="error", error=str(exc))
        raise
    return job


def submit_analysis_job_from_audio(
    audio_path: Path,
    *,
    filename: str,
    settings: AnalysisSettings | None = None,
    move_audio: bool = False,
    hold: bool = False,
    label: str | None = None,
    record_id: str | None = None,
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
    plan = _plan_analysis(settings)

    store = _get_job_store()
    job_id = (
        uuid.uuid5(uuid.NAMESPACE_URL, f"practice-take:{record_id}").hex
        if record_id else uuid.uuid4().hex
    )
    with locked_file(store.root / "take-finalization") if record_id else nullcontext():
        existing = store.get(job_id) if record_id else None
        if (
            existing is not None
            and store.resolve_audio_path(job_id, existing.audio_path) is not None
            and (existing.error or {}).get("code") != CODE_AUDIO_NOT_FOUND
        ):
            return job_id
        safe_filename = Path(filename).name or "realtime-session.wav"
        require_audio_suffix(safe_filename)
        require_audio_suffix(audio_path)
        durable_audio = store.artifact_path(job_id, safe_filename)
        job = Job.new(
            id=job_id,
            input={
                **settings.model_dump(mode="json", exclude_none=True),
                **({"record_id": record_id} if record_id else {}),
            },
            audio_path=store.stored_audio_path(durable_audio),
            filename=safe_filename,
            label=label,
        )
        if hold:
            job = job.with_updates(
                status="held",
                phase="held",
                message="Held — waiting for save",
            )
        current = job
        if existing is None:
            store.create(job)
        else:
            # Errored until the audio is back, so a crash before the copy below leaves a
            # job this path repairs on the next try.
            current = existing
            while (moved := store.advance(
                job_id, expect=(current.status, current.attempt), to="error",
                error={"code": CODE_AUDIO_NOT_FOUND}, audio_path=job.audio_path,
                filename=job.filename, input=job.input, label=job.label,
            )) is None:
                if (reread := store.get(job_id)) is None:
                    return job_id
                current = reread
            current = moved
        try:
            if move_audio:
                shutil.move(str(audio_path), durable_audio)
            else:
                shutil.copy2(audio_path, durable_audio)
        except Exception:
            if existing is None:
                store.delete(job_id)
            raise

        if hold:
            if existing is not None:
                store.advance(
                    job_id, expect=("error", current.attempt), to="held", message=job.message,
                    error=None,
                )
            return job_id
        _submit_analysis(
            job_id, durable_audio, plan, expect=(current.status, current.attempt),
            message=job.message,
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
    *, attempt: int, rerun_of: str | None = None, input_sha256: str | None = None,
    edited_transcript: EditedTranscript | None = None,
) -> None:
    """Run full analysis + timeline extraction in a background thread.

    ``config`` defaults to a fresh ``AnalysisConfig()`` so background
    workers triggered without sidebar overrides keep the historical
    behavior. ``whisper_model`` defaults to the persisted user config so
    the web flow mirrors the CLI default. ``attempt`` is the generation
    :func:`_submit_analysis` reserved for this worker; every write it makes is
    fenced on that value. With ``edited_transcript`` the analysis runs with the
    person's words and Whisper does not run.
    """
    # The status this worker last wrote; each write expects it at this worker's attempt.
    status: JobStatus = "queued"

    def step(to: JobStatus, message: str) -> bool:
        nonlocal status
        moved = _update_job(job_id, expect=(status, attempt), to=to, message=message)
        if moved:
            status = to
        return moved

    try:
        # Loading audio is step 1 with queued (SYSTEM-STATES.md); the status moves on
        # only when transcription or analysis begins.
        if not step("queued", "Loading audio..."):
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
        user_config = load_config()
        effective_model = whisper_model or user_config.whisper_model
        effective_backend = whisper_backend or user_config.whisper_backend
        if edited_transcript is not None:
            transcription: tuple[TranscriptResult | None, dict[str, Any]] | None = (
                edited_transcript.transcript_result(), {"state": "available", "source": "edited"},
            )
        else:
            transcription = transcribe_for_analysis(
                audio_path, job_id=job_id, model=effective_model, backend=effective_backend,
                language=resolved_alignment_language, sibilant_method=config.sibilant_method,
                begin=lambda: step("transcribing", "Transcribing with Whisper..."),
            )
        if transcription is None:
            return
        transcript, transcript_status = transcription

        def progress(message: str) -> None:
            if not step("analyzing", message):
                raise PipelineCancelledError()

        def resolve_speaker(workspace: AnalysisWorkspace) -> tuple[
            SpeakerEmbeddingData | None, tuple[SpeakerSimilarityResult | None, str | None]
        ]:
            embedding, reason = try_compute_speaker_embedding(
                workspace.sound, workspace.audio_info.sample_rate,
            )
            if embedding is None:
                logger.info("Session embedding unavailable for job %s (%s).", job_id, reason)
            return embedding, try_compute_speaker_similarity(
                workspace.sound, workspace.audio_info.sample_rate, config,
                speaker_embedding=embedding,
            )

        output = run_report_stage(
            sound, audio_path, config=config,
            show_classification=user_config.show_classification,
            model=effective_model, backend=effective_backend,
            alignment_backend=requested_alignment_backend,
            alignment_language=resolved_alignment_language,
            transcript=transcript, transcript_status=transcript_status,
            resolve_speaker=resolve_speaker, progress=progress,
            rerun_of=rerun_of, input_sha256=input_sha256,
            edited_word_count=None if edited_transcript is None
            else edited_transcript.changed_word_count,
        )
        session_embedding = output.speaker_embedding
        web_result_blob = output.report

        if session_embedding is not None and not save_job_session_embedding(
            _get_job_store(), job_id, attempt=attempt, embedding=session_embedding,
        ):
            return

        saved = _mark_job_terminal(
            job_id, expect=(status, attempt), to="done", result=web_result_blob
        )
        if saved and rerun_of is not None:
            replace_rerun_source(_get_job_store(), job_id)

    except PipelineCancelledError:
        return
    except (AudioLoadError, AudioTooShortError, UnusableAudioError) as e:
        _mark_job_terminal(job_id, expect=(status, attempt), to="error", error=str(e))
    except Exception as e:
        logger.exception("Web analysis failed for job %s.", job_id)
        _mark_job_terminal(
            job_id, expect=(status, attempt), to="error", error=f"Analysis failed: {e}"
        )
    finally:
        _submitted_attempts.discard((job_id, attempt))
