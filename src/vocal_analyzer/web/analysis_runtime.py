"""REST API routes for the vocal-analyzer web frontend."""

from __future__ import annotations

import atexit
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import time
import uuid
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final, Literal

from fastapi import UploadFile

from vocal_analyzer.cli.config import load_config
from vocal_analyzer.engine.alignment import (
    DEFAULT_ALIGNMENT_LANGUAGE,
    AlignmentBackendError,
    AlignmentUnavailableError,
    build_alignment_data,
)
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    AnalysisWorkspace,
    SpeakerEmbeddingData,
    prepare_analysis_workspace,
    try_compute_speaker_embedding,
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
from vocal_analyzer.models.profiles import (
    EXPRESSIVENESS_METRIC,
    PITCH_METRIC,
    RESONANCE_METRIC,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.models.timeline import (
    AlignmentData,
    AlignmentLayerState,
    SegmentLayerStatus,
    TimelineData,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment
from vocal_analyzer.storage.jobs import Job, JobStore
from vocal_analyzer.storage.jobs import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.storage.session_embeddings import (
    SessionEmbedding,
    save_session_embedding,
)
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import (
    build_evidence_status,
    build_metric_displays,
    metric_display_to_dict,
)
from vocal_analyzer.visualizations.vowel_charts import (
    render_vowel_bars_svg,
    render_vowel_space_svg,
)
from vocal_analyzer.web import results_view
from vocal_analyzer.web.audio_policy import require_audio_suffix
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings, analysis_settings_payload
from vocal_analyzer.web.errors import (
    CODE_AUDIO_NOT_FOUND,
    CODE_JOB_NOT_COMPLETE,
    CODE_JOB_NOT_FOUND,
    CODE_JOB_READ_FAILED,
    CODE_SCHEMA_UNSUPPORTED,
    CODE_SESSION_NOT_FOUND,
    CODE_SESSION_READ_FAILED,
    ApiError,
    RaisedApiError,
)
from vocal_analyzer.web.events import JobEvent, JobEventBus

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
# Minimum wall-clock gap between watchdog sweeps triggered by request traffic.
# The dashboard polls every 1-2s during analysis and several async routes run
# the sweep inline; without a floor that is one job scan per request. Stuck
# jobs are defined by a 30-minute silence, so a coarse sweep cadence loses
# nothing. Tests set this to 0 (and/or pass an explicit ``now``) to force a
# deterministic sweep on every call.
WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS = 30.0
# Monotonic timestamp of the last request-triggered sweep; ``None`` until the
# first sweep. Only consulted when ``_expire_jobs`` is called without an explicit
# ``now`` (i.e. real request traffic, not a test driving a fixed clock).
_last_watchdog_sweep_monotonic: float | None = None
# Top-level module names considered "optional transcription dependencies".
# An ImportError inside the transcription try-block is re-classified as
# "unavailable" (with an install hint) only if the failing module is in
# this set. Any other ImportError — notably first-party module failures
# (vocal_analyzer.engine.vowel_formants, models.timeline) — falls through
# to the generic error handler so a refactor breakage can't be disguised
# as a missing install.
_OPTIONAL_TRANSCRIPTION_MODULES: frozenset[str] = frozenset(
    {
        "faster_whisper",
        "ctranslate2",
        "mlx",
        "mlx_whisper",
        "onnxruntime",
    }
)


# Headline metrics surfaced per session (Home library + standing strip + trend).
# One canonical default field per family, matching the registry policy so Home
# and Studio agree (resonance = formant dispersion). The storage layer owns the
# key set — it denormalizes exactly these scalars into the jobs table — so this
# is an alias of that single source of truth, not a second copy to keep in sync.
def run_workspace_analysis(
    workspace: AnalysisWorkspace,
    *,
    config: AnalysisConfig,
    transcript_segments: list[TranscriptSegment] | None = None,
    speaker_embedding: SpeakerEmbeddingData | None = None,
) -> AnalysisResult:
    """Analyze an already-prepared acoustic workspace."""
    return _analyze_workspace(
        workspace,
        config=config,
        transcript_segments=transcript_segments,
        speaker_embedding=speaker_embedding,
    )


def extract_timeline_from_prepared_workspace(workspace: AnalysisWorkspace) -> TimelineData:
    """Extract timeline data from a prepared workspace."""
    return _extract_timeline_from_workspace(workspace)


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


def _mark_job_terminal(job_id: str, *, status: str, error: str | None = None,
                       attempt: int | None = None, result: dict[str, Any] | None = None) -> None:
    fields: dict[str, Any] = {"status": status, "error": error}
    if result is not None:
        fields.update(result=result, progress="Complete")
    _update_job(job_id, attempt=attempt, **fields)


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


def _update_job(job_id: str, *, attempt: int | None = None, **fields: Any) -> bool:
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
        updated = _get_job_store().update(job_id, expected_attempt=attempt, **store_fields)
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
    """Test seam: one durable job in wire-snapshot form."""
    job = _get_job_store().get(job_id)
    return None if job is None else _job_to_snapshot(job)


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


def _job_not_found_error() -> RaisedApiError:
    return RaisedApiError(
        ApiError(code=CODE_JOB_NOT_FOUND, message="Job not found", status=404),
    )


def _session_not_found_error() -> RaisedApiError:
    return RaisedApiError(
        ApiError(code=CODE_SESSION_NOT_FOUND, message="Session not found", status=404),
    )


def _load_job_record(job_id: str, *, resource: Literal["job", "session"] = "job") -> Job:
    """Read one durable job row, mapping every storage failure to the envelope.

    ``resource`` picks the job/session wording: the schema-unsupported
    message, the read-failure code, and the 404 code. Single-sourcing the
    guard keeps the routes that need a row wire-identical instead of each
    hand-rolling (and drifting on) the same three failure branches.
    """
    is_session = resource == "session"
    try:
        job = _get_job_store().get(job_id)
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
        raise _session_not_found_error() if is_session else _job_not_found_error()
    return job


def _load_saved_session(session_id: str) -> Job:
    """Load a saved session: a completed, labeled analyze job."""
    job = _load_job_record(session_id, resource="session")
    if job.kind != "analyze" or job.status != "done" or job.label is None:
        raise _session_not_found_error()
    return job


def _require_job_audio(job: Job, *, message: str) -> Path:
    """Return the job's persisted audio path, or a structured 404."""
    audio_path = Path(job.audio_path) if job.audio_path else None
    if (
        audio_path is None
        or not audio_path.resolve().is_relative_to(_get_job_store().root.resolve())
        or not audio_path.exists()
    ):
        raise RaisedApiError(
            ApiError(code=CODE_AUDIO_NOT_FOUND, message=message, status=404),
        )
    return audio_path


def _watchdog_check(now: float | None = None) -> None:
    """Flip non-terminal jobs with stale heartbeats to ``error``.

    The scan is a pure index read (``JobStore.list_active``): it returns only
    id/status/updated_at for non-terminal jobs and never opens a result blob,
    so a directory full of completed sessions costs nothing here.

    Scan and flip are two steps, not one critical section: a worker may complete
    a job between the ``list_active`` snapshot and the flip. The flip is therefore
    status-guarded (``transition(from_status=...)``) so a just-landed ``done``
    wins — the sweep only overwrites a job still sitting in the exact status the
    scan observed. The job-update event is published only when the transition
    actually wins.
    """
    current_time = datetime.fromtimestamp(now, tz=UTC) if now is not None else datetime.now(UTC)
    cutoff = current_time - timedelta(seconds=WATCHDOG_TIMEOUT_SECONDS)
    try:
        active = _get_job_store().list_active(kind="analyze")
    except (OSError, sqlite3.Error):
        logger.exception("Watchdog skipped job scan after a storage read failure.")
        return
    for row in active:
        try:
            updated_at = datetime.fromisoformat(row.updated_at)
        except ValueError:
            logger.warning("Watchdog: job %s has invalid updated_at.", row.id)
            continue
        if updated_at > cutoff:
            continue
        if row.status == "held":
            # An abandoned hold (the recap was never resolved). Erroring it
            # would strand the WAV with no API path to remove it; delete the
            # job and its audio — that is the held design's bounded lifetime.
            # Status-guarded: a Save that just transitioned the job out of
            # `held` must not lose its audio to this sweep.
            try:
                if _get_job_store().delete_if_status(row.id, "held"):
                    logger.warning(
                        "Watchdog: deleted held job %s — abandoned for >%ds "
                        "without a Save/Discard decision.",
                        row.id,
                        WATCHDOG_TIMEOUT_SECONDS,
                    )
            except (OSError, sqlite3.Error):
                # A transient failure (a locked DB) on one held delete must not
                # abort the sweep or bubble a 500 out of the calling route. A
                # failure before the row commit leaves the held row indexed for
                # the next sweep; a failed rmtree after it leaves an orphan
                # directory that sweep_orphan_job_dirs reclaims.
                logger.exception(
                    "Watchdog: failed to delete stale held job %s; "
                    "its row remains held and the next sweep will retry.",
                    row.id,
                )
            continue
        _flip_stale_job_to_error(row.id, from_status=row.status)


def _flip_stale_job_to_error(job_id: str, *, from_status: str) -> None:
    """Flip one stale job to ``error`` iff it is still in ``from_status``.

    Routes through the status-guarded ``transition`` so a worker that completed
    between the scan and this call keeps its ``done`` result. Publishes the
    job-update event only when the transition wins; a lost race is a silent
    no-op (the winning writer already published its own state).
    """
    try:
        updated = _get_job_store().transition(
            job_id,
            from_status=from_status,  # type: ignore[arg-type]
            status="error",
            phase="error",
            error={"code": CODE_JOB_NOT_COMPLETE, "message": WATCHDOG_STUCK_ERROR_MESSAGE},
        )
    except (OSError, sqlite3.Error, JobSchemaError):
        logger.exception("Watchdog: failed to flip stale job %s to error.", job_id)
        return
    if updated is None:
        # The job left ``from_status`` between the scan and the flip — most
        # often a worker landing ``done``. Leave the winner's state untouched.
        return
    _publish_job_update(job_id, updated)
    logger.error(
        "Watchdog: job %s had no heartbeat for >%ds — marked errored.",
        job_id,
        WATCHDOG_TIMEOUT_SECONDS,
    )


def _expire_jobs(now: float | None = None) -> None:
    """Run lightweight maintenance for durable jobs.

    Throttled: request traffic (``now`` unset) runs the sweep at most once per
    ``WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS`` so the dashboard's 1-2s polling does
    not trigger a scan per request. A caller passing an explicit ``now`` (tests
    driving a fixed clock) always sweeps.
    """
    global _last_watchdog_sweep_monotonic
    if now is None:
        current = time.monotonic()
        last = _last_watchdog_sweep_monotonic
        if last is not None and current - last < WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS:
            return
        _last_watchdog_sweep_monotonic = current
    _watchdog_check(now=now)


def reconcile_abandoned_jobs() -> None:
    """Mark in-progress jobs from a previous process as errored on startup.

    Scans only non-terminal rows via the index (``list_active``), so a single
    corrupt/unsupported result blob on some *completed* session can no longer
    abort reconciling every job. Each per-job flip is also isolated: a failure
    on one job is logged and skipped, never aborting the rest of the sweep.
    """
    try:
        active = _get_job_store().list_active(kind="analyze")
    except (OSError, sqlite3.Error):
        logger.exception("Failed to reconcile abandoned jobs on startup.")
        return
    for row in active:
        if row.status == "held":
            # The recap that owned this hold died with the previous process —
            # nothing can resolve it now. Delete (status-guarded) rather than
            # error: an errored ex-hold would strand the WAV forever.
            try:
                if _get_job_store().delete_if_status(row.id, "held"):
                    logger.warning(
                        "Reconcile: deleted held job %s from a previous process.",
                        row.id,
                    )
            except (OSError, sqlite3.Error):
                # Isolate the sweep: one held delete failing (e.g. a locked DB)
                # must not abort reconciling the remaining abandoned jobs. A
                # failure before the row commit leaves the row held for a later
                # sweep; leftover directories go to sweep_orphan_job_dirs.
                logger.exception(
                    "Reconcile: failed to delete held job %s; "
                    "its row remains held and a later sweep will retry.",
                    row.id,
                )
            continue
        try:
            _update_job(
                row.id,
                status="error",
                error="Process restarted before analysis completed.",
            )
        except (RuntimeError, JobSchemaError):
            logger.exception("Reconcile: failed to flip abandoned job %s to error.", row.id)


def prune_errored_jobs(
    retention_days: int | None = None,
    now: float | None = None,
    *,
    should_stop: Callable[[], bool] | None = None,
) -> None:
    """Delete errored analyze jobs (and their audio) older than the retention window.

    Errored analyses — failed runs, watchdog-flipped stalls, reconcile-flipped
    restarts — are terminal and otherwise keep their directories (including any
    audio) forever (#342). This sweep reclaims them once they are older than
    ``retention_days`` (from ``config.errored_job_retention_days``; 0 disables
    the sweep). It is wired on startup like :func:`reconcile_abandoned_jobs`.

    Only ``error`` rows are ever touched — never held/queued/analyzing/done —
    and each delete is status-guarded (:meth:`JobStore.delete_if_status`), so a
    concurrent retry that just flipped a job back to ``queued`` keeps its audio.
    Deleting user audio is destructive, so every reclaimed job is logged.

    ``retention_days``/``now`` are injectable for tests; production reads the
    config and the wall clock. Age is measured from ``updated_at`` (when the job
    entered ``error``); a job exactly ``retention_days`` old is reclaimed.
    """
    try:
        store = _get_job_store()
        store.sweep_orphan_job_dirs()
    except (OSError, sqlite3.Error):
        logger.exception("Retention sweep could not reclaim orphaned job directories.")
        return
    if retention_days is None:
        retention_days = load_config().errored_job_retention_days
    if retention_days <= 0:
        # 0 (or a defensively-clamped negative) disables the sweep — keep every
        # errored job until it is deleted by hand.
        return
    current_time = datetime.fromtimestamp(now, tz=UTC) if now is not None else datetime.now(UTC)
    cutoff = current_time - timedelta(days=retention_days)
    try:
        errored = store.list_by_status("error", kind="analyze")
    except (OSError, sqlite3.Error):
        logger.exception("Retention sweep skipped after a storage read failure.")
        return
    for row in errored:
        if should_stop is not None and should_stop():
            logger.info("Retention sweep stopped before processing job %s.", row.id)
            return
        try:
            updated_at = datetime.fromisoformat(row.updated_at)
        except ValueError:
            logger.warning("Retention sweep: job %s has invalid updated_at.", row.id)
            continue
        if updated_at > cutoff:
            continue
        try:
            if store.delete_if_status(row.id, "error"):
                # This is a destructive delete of user audio at WARNING level:
                # carry enough context (when it errored, which directory went)
                # for a user hunting a vanished take to correlate it.
                logger.warning(
                    "Retention sweep: deleted errored job %s (dir %s, and its "
                    "audio) — errored since %s, past the %d-day retention window.",
                    row.id,
                    store.jobs_dir / row.id,
                    row.updated_at,
                    retention_days,
                )
        except (OSError, sqlite3.Error):
            # Isolate the sweep: one failed delete (a locked DB) must not abort
            # reclaiming the remaining errored jobs. A failure before the row
            # commit leaves the error row indexed for the next sweep; leftover
            # directories go to sweep_orphan_job_dirs.
            logger.exception(
                "Retention sweep: failed to reclaim errored job %s; "
                "its row remains errored and the next sweep will retry.",
                row.id,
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


def _submit_analysis(job_id: str, audio_path: Path, plan: _AnalysisPlan) -> None:
    """Hand a prepared job to the shared analysis executor."""
    job = _get_job_store().submit(job_id)
    if job is None:
        return
    try:
        _executor.submit(
            _run_analysis, job_id, audio_path, plan.config, plan.whisper_model,
            plan.whisper_backend, plan.alignment_backend, plan.alignment_language,
            attempt=job.attempt,
        )
    except Exception as exc:
        _mark_job_terminal(job_id, status="error", error=str(exc), attempt=job.attempt)
        raise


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
    plan = _plan_analysis(settings)

    job_id = uuid.uuid4().hex
    safe_filename = Path(filename).name or "realtime-session.wav"
    require_audio_suffix(safe_filename)
    require_audio_suffix(audio_path)
    store = _get_job_store()
    durable_audio = store.artifact_path(job_id, safe_filename)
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
    try:
        if move_audio:
            shutil.move(str(audio_path), durable_audio)
        else:
            shutil.copy2(audio_path, durable_audio)
    except Exception:
        store.delete(job_id)
        raise

    if hold:
        return job_id
    _submit_analysis(job_id, durable_audio, plan)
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
    *, attempt: int,
) -> None:
    """Run full analysis + timeline extraction in a background thread.

    ``config`` defaults to a fresh ``AnalysisConfig()`` so background
    workers triggered without sidebar overrides keep the historical
    behaviour. ``whisper_model`` defaults to the persisted user config so
    the web flow mirrors the CLI default. ``attempt`` is the generation
    :meth:`JobStore.submit` reserved for this worker; every write it makes is
    fenced on that value.
    """
    try:
        if not _update_job(
            job_id, attempt=attempt, status="analyzing", progress="Loading audio..."
        ):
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
        transcript = None
        transcript_status = None
        try:
            if not _update_job(
                job_id,
                attempt=attempt,
                status="transcribing",
                progress="Transcribing with Whisper...",
            ):
                return
            from vocal_analyzer.engine.transcription import (
                WhisperNotAvailableError,
                transcribe_audio,
            )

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
            attempt=attempt,
            status="analyzing",
            progress="Extracting pitch, formants, HNR...",
        ):
            return
        workspace = prepare_analysis_workspace(
            sound,
            config=config,
        )
        session_embedding, embedding_reason = try_compute_speaker_embedding(
            workspace.sound,
            workspace.audio_info.sample_rate,
        )
        if session_embedding is None:
            logger.info(
                "Session embedding unavailable for job %s (%s).",
                job_id,
                embedding_reason or "unknown",
            )
        analysis_kwargs: dict[str, Any] = {
            "config": config,
            "transcript_segments": transcript.segments if transcript is not None else None,
        }
        if session_embedding is not None:
            # Avoid a second WeSpeaker inference when this analysis also has a
            # named speaker-similarity reference enabled.
            analysis_kwargs["speaker_embedding"] = session_embedding
        result = run_workspace_analysis(workspace, **analysis_kwargs)
        analysis_payload = result.to_dict()
        selected_formant_ceiling = workspace.selected_formant_ceiling_hz
        pitch_median = result.pitch.median

        if not _update_job(job_id, attempt=attempt, progress="Building timeline data..."):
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
                        # The reused Burg object shares the whole-recording
                        # ceiling; pass it so out-of-band readings are discarded
                        # here too (#421), not just when a local object is built.
                        ceiling_hz=selected_formant_ceiling,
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
        effective_profile = results_view._effective_profile_for_result(result)
        metric_displays = build_metric_displays(result, goal_profile=effective_profile)
        metric_payloads = [metric_display_to_dict(m) for m in metric_displays]
        summary = generate_summary(
            result, profile=effective_profile, show_classification=load_config().show_classification
        )

        # Render vowel charts server-side via the shared visualizations
        # module so the dashboard mirrors the standalone HTML report.
        vowel_space_svg = render_vowel_space_svg(result) or None
        vowel_bars_svg = render_vowel_bars_svg(result) or None

        # Build ranges info for the frontend
        ranges_data = {
            name: results_view._serialize_range(rng)
            for name, rng in results_view.FRONTEND_RANGES.items()
        }

        web_result_blob = {
            "analysis": analysis_payload,
            "analysis_settings": analysis_settings_payload(
                config,
                model=effective_model,
                backend=effective_backend,
                alignment_backend=requested_alignment_backend,
                alignment_language=resolved_alignment_language,
            ),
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
            "target_directions": dict(effective_profile.target_directions),
            "targets": {
                "pitch": results_view._target_band(effective_profile, PITCH_METRIC),
                "resonance": results_view._target_band(effective_profile, RESONANCE_METRIC),
                "expressiveness": results_view._target_band(
                    effective_profile, EXPRESSIVENESS_METRIC
                ),
            },
            "vowel_space_svg": vowel_space_svg,
            "vowel_bars_svg": vowel_bars_svg,
        }

        if session_embedding is not None:
            vector, model_name, model_version = session_embedding
            store = _get_job_store()
            try:
                # The attempt check is a plain read, so a retry can fence this
                # worker in the moment before the write lands. The sidecar is
                # optional and a stale one beside a fenced row is ignored by
                # every reader.
                if not store.attempt_is_current(job_id, attempt):
                    return
                save_session_embedding(
                    store.session_embedding_path(job_id),
                    SessionEmbedding(
                        embedding=tuple(float(value) for value in vector),
                        model_name=model_name,
                        model_version=model_version,
                    ),
                )
            except (OSError, TypeError, ValueError, sqlite3.Error):
                # The optional trajectory must never turn an otherwise valid
                # acoustic analysis into an errored job.
                logger.exception("Failed to persist session embedding for job %s.", job_id)

        _mark_job_terminal(job_id, attempt=attempt, status="done", result=web_result_blob)

    except (AudioLoadError, AudioTooShortError, UnusableAudioError) as e:
        _mark_job_terminal(job_id, attempt=attempt, status="error", error=str(e))
    except Exception as e:
        logger.exception("Web analysis failed for job %s.", job_id)
        _mark_job_terminal(job_id, attempt=attempt, status="error", error=f"Analysis failed: {e}")
