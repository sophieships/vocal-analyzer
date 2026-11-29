"""Durable-job upkeep: the stale-job watchdog, startup reconcile, owed re-run replacements and
errored-job retention."""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from vocal_analyzer.config import load_config
from vocal_analyzer.storage.job_rows import ActiveJobRow
from vocal_analyzer.storage.job_rows import UnsupportedSchemaVersionError as JobSchemaError
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.errors import CODE_JOB_NOT_COMPLETE
from vocal_analyzer.web.practice_records import load_practice_records
from vocal_analyzer.web.rerun_completion import replace_rerun_source

logger = logging.getLogger(__name__)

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
# first sweep. Only consulted when ``expire_jobs`` is called without an explicit
# ``now`` (i.e. real request traffic, not a test driving a fixed clock).
_last_watchdog_sweep_monotonic: float | None = None


def watchdog_check(now: float | None = None) -> None:
    """Error stalled jobs and delete abandoned holds, once 30 minutes stale.

    A job counts as stalled when it is running (``transcribing`` or
    ``analyzing``) and its last progress write is older than the timeout; every
    worker write sets ``updated_at``, so a running row's age is the time since
    that write. A ``queued`` job is waiting for a worker and is errored only when
    the analysis runtime holds no worker for its attempt. A stale ``held`` job
    is deleted with its audio.

    The scan is a pure index read (``JobStore.list_active``) that never opens a
    result blob. Scan and flip are two steps, so the flip is guarded on the
    status, attempt and ``updated_at`` the scan read: a worker that completed,
    wrote progress or was retried in between keeps its job, and the job-update
    event is published only when the flip wins.
    """
    current_time = datetime.fromtimestamp(now, tz=UTC) if now is not None else datetime.now(UTC)
    cutoff = current_time - timedelta(seconds=WATCHDOG_TIMEOUT_SECONDS)
    try:
        active = analysis_runtime._get_job_store().list_active(kind="analyze")
    except (OSError, sqlite3.Error):
        logger.exception("Watchdog skipped job scan after a storage read failure.")
        return
    submitted_attempts = analysis_runtime.submitted_attempts()
    for row in active:
        try:
            updated_at = datetime.fromisoformat(row.updated_at)
        except ValueError:
            logger.warning("Watchdog: job %s has invalid updated_at.", row.id)
            continue
        if updated_at > cutoff:
            continue
        if row.status == "queued" and (row.id, row.attempt) in submitted_attempts:
            continue
        if row.status == "held":
            # An abandoned hold (the recap was never resolved). Erroring it
            # would strand the WAV with no API path to remove it; delete the
            # job and its audio — that is the held design's bounded lifetime.
            # Status-guarded: a Save that just transitioned the job out of
            # `held` must not lose its audio to this sweep.
            try:
                if analysis_runtime._get_job_store().delete_if_status(row.id, "held"):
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
        flip_stale_job_to_error(row)


def flip_stale_job_to_error(row: ActiveJobRow) -> None:
    """Flip one stale job to ``error`` iff its row is unchanged since the scan.

    The ``advance`` is guarded on the scanned status, attempt and
    ``updated_at``, so a worker that completed, wrote progress or was retried
    after the scan keeps its job. Publishes the job-update event only when the
    transition wins; a lost race is a silent no-op (the winning writer already
    published its own state).
    """
    job_id = row.id
    try:
        updated = analysis_runtime._get_job_store().advance(
            job_id,
            expect=(row.status, row.attempt),
            expect_updated_at=row.updated_at,
            to="error",
            error={"code": CODE_JOB_NOT_COMPLETE, "message": WATCHDOG_STUCK_ERROR_MESSAGE},
        )
    except (OSError, sqlite3.Error, JobSchemaError):
        logger.exception("Watchdog: failed to flip stale job %s to error.", job_id)
        return
    if updated is None:
        # The row changed between the scan and the flip: a worker landed
        # ``done``, wrote progress, or a retry took a new attempt. Leave it.
        return
    analysis_runtime._publish_job_update(job_id, updated)
    logger.error(
        "Watchdog: job %s had no heartbeat for >%ds — marked errored.",
        job_id,
        WATCHDOG_TIMEOUT_SECONDS,
    )


def expire_jobs(now: float | None = None) -> None:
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
    watchdog_check(now=now)


def reconcile_abandoned_jobs() -> None:
    """Mark in-progress jobs from a previous process as errored on startup.

    Scans only non-terminal rows via the index (``list_active``), so a single
    corrupt/unsupported result blob on some *completed* session can no longer
    abort reconciling every job. Each per-job flip is also isolated: a failure
    on one job is logged and skipped, never aborting the rest of the sweep.
    """
    try:
        active = analysis_runtime._get_job_store().list_active(kind="analyze")
    except (OSError, sqlite3.Error):
        logger.exception("Failed to reconcile abandoned jobs on startup.")
        return
    for row in active:
        if row.status == "held":
            # The recap that owned this hold died with the previous process —
            # nothing can resolve it now. Delete (status-guarded) rather than
            # error: an errored ex-hold would strand the WAV forever.
            try:
                if analysis_runtime._get_job_store().delete_if_status(row.id, "held"):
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
            analysis_runtime._mark_job_terminal(
                row.id,
                expect=(row.status, row.attempt),
                to="error",
                error="Process restarted before analysis completed.",
            )
        except (RuntimeError, JobSchemaError):
            logger.exception("Reconcile: failed to flip abandoned job %s to error.", row.id)


def finish_rerun_replacements(store: JobStore) -> None:
    """Finish each replacement a stopped server left owed: a done re-run whose source session
    is still saved replaces it now (ADR 0004).

    The worker replaces the source right after the re-run's ``done`` write, so a crash between
    the two, or a failure inside the replacement, leaves both sessions. This runs the same
    ``replace_rerun_source``; once it has run, the query finds nothing.
    """
    try:
        owed = store.reruns_with_saved_source()
    except sqlite3.Error:
        logger.exception("Failed to read the re-runs that still owe their replacement.")
        return
    for job_id in owed:
        try:
            replace_rerun_source(store, job_id)
        except (OSError, sqlite3.Error, JobSchemaError):
            logger.exception("Re-run %s could not be read to finish its replacement.", job_id)


def date_reruns_by_their_takes() -> None:
    """Give each re-run saved before #1334 the date of the take it re-ran.

    Those re-runs kept the day they were made, and the take they replaced is deleted, so its
    date survives only on the practice record the re-run inherited: a re-run whose record is
    older than it takes the record's time, the moment the take was saved. A re-run of an
    upload has no record and keeps the day it was made. Re-runs made since carry the take's
    date from creation, so they never qualify. Only a qualifying row's blob is read.
    """
    store = analysis_runtime._get_job_store()
    try:
        saved_at = {record.id: record.timestamp for record in load_practice_records()}
        take_of = {
            job_id: saved_at[record_id]
            for record_id, job_id in store.analyses_by_record().items()
            if record_id in saved_at
        }
        cursor: str | None = None
        candidates: list[tuple[str, str]] = []
        while True:
            rows, cursor = store.list_session_headlines(
                kind="analyze",
                status="done",
                label_set=True,
                limit=200,
                cursor=cursor,
                skip_read_errors=True,
            )
            candidates += [
                (row.id, take_of[row.id])
                for row in rows
                if row.id in take_of
                and datetime.fromisoformat(take_of[row.id]) < datetime.fromisoformat(row.created_at)
            ]
            if cursor is None:
                break
    except (OSError, sqlite3.Error):
        logger.exception("Failed to read sessions to date re-runs by their takes.")
        return
    for job_id, taken in candidates:
        try:
            job = store.get(job_id)
            if job is not None and "rerun_of" in job.input:
                store.update(job_id, created_at=taken, updated_at=job.updated_at)
                logger.info("Dated re-run %s by its take, %s.", job_id, taken)
        except (OSError, sqlite3.Error, JobSchemaError):
            logger.exception("Failed to date re-run %s by its take.", job_id)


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
        store = analysis_runtime._get_job_store()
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
