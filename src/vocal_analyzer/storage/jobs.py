"""SQLite-indexed durable job storage: job state transitions and index queries.

``JobStore`` builds on :class:`~vocal_analyzer.storage.job_storage.JobStorage`,
which owns the per-thread SQLite connections, the job blobs and deletion.
"""

from __future__ import annotations

import builtins
import json
import logging
import sqlite3
from typing import Any, Final

from vocal_analyzer.models.session import SESSION_HEADLINE_KEYS
from vocal_analyzer.storage.job_cursor import decode_cursor, encode_cursor
from vocal_analyzer.storage.job_headlines import HEADLINE_COLUMNS, extract_headline_values
from vocal_analyzer.storage.job_rows import (
    ActiveJobRow,
    Job,
    JobKind,
    JobReadError,
    JobStatus,
    SessionHeadline,
    UnsupportedSchemaVersionError,
)
from vocal_analyzer.storage.job_storage import JobStorage

logger = logging.getLogger(__name__)

#: Statuses a job never leaves. The watchdog/reconcile sweeps only care about
#: the complement (queued/held/transcribing/analyzing), so ``list_active`` filters
#: on ``status NOT IN`` these — a pure index scan with zero blob reads.
_TERMINAL_STATUSES: Final = ("done", "error")


class JobStore(JobStorage):
    """SQLite index plus JSON job blobs under ``jobs/<id>/``."""

    def _upsert_row(
        self, conn: sqlite3.Connection, job: Job, *, expected_attempt: int | None = None,
    ) -> None:
        columns: tuple[str, ...] = (
            "kind", "status", "phase", "message", "created_at", "updated_at",
            "label", "audio_path", "filename", "error_code", "schema_version", "attempt",
        )
        values: tuple[Any, ...] = (
            job.kind, job.status, job.phase, job.message, job.created_at, job.updated_at,
            job.label, job.audio_path, job.filename, (job.error or {}).get("code"),
            job.schema_version, job.attempt,
        )
        columns += ("record_id", "rerun_of")
        values += (job.input.get("record_id"), job.input.get("rerun_of"))
        if job.result is not None:
            columns += (*HEADLINE_COLUMNS, "analysis_method_version")
            analysis = job.result.get("analysis")
            versions = (
                analysis.get("analysis_method_version", "1") if isinstance(analysis, dict) else "1"
            )
            values += (*extract_headline_values(job.result), json.dumps(versions))
        assignments = ", ".join(f"{column} = ?" for column in columns)
        if expected_attempt is not None:
            conn.execute(
                f"UPDATE jobs SET {assignments} WHERE id = ? AND attempt = ?",
                (*values, job.id, expected_attempt),
            )
        else:
            placeholders = ", ".join("?" for _ in columns)
            updates = ", ".join(f"{column}=excluded.{column}" for column in columns)
            conn.execute(
                f"INSERT INTO jobs (id, {', '.join(columns)}) VALUES (?, {placeholders}) "
                f"ON CONFLICT(id) DO UPDATE SET {updates}",
                (job.id, *values),
            )

    def create(self, job: Job) -> Job:
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO jobs (id, kind, status, phase, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (job.id, job.kind, job.status, job.phase, job.created_at, job.updated_at),
            )
            self._upsert_row(conn, job)
            self._write_blob(job)
            receipt = self.deletion_receipt(job.id)
            receipt.unlink(missing_ok=True)
        return job

    def update(
        self, job_id: str, *, expected_attempt: int | None = None, **fields: Any
    ) -> Job | None:
        # The row-gated get() runs inside the write transaction (same
        # thread-local connection), so an update cannot resurrect a job that a
        # concurrent delete already removed (``_write_blob`` would otherwise
        # recreate the directory and ``_upsert_row`` would re-INSERT the row).
        with self._transaction() as conn:
            row = conn.execute("SELECT attempt FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None or (expected_attempt is not None and row["attempt"] != expected_attempt):
                return None
            current = self.read_job_blob(job_id, include_result=False)
            if current is None:
                return None
            if fields.get("status") == "error" and expected_attempt is None:
                fields["attempt"] = current.attempt + 1
            if fields.get("status") == "done" and current.label is None:
                fields.setdefault("label", current.filename or current.id)
            updated = current.with_updates(**fields)
            self._upsert_row(conn, updated, expected_attempt=row["attempt"])
            self._write_blob(updated)
        return updated

    def analyses_by_record(self) -> dict[str, str]:
        """The newest analysis of each practice record, keyed by the record's id: the latest
        recording, then the latest analysis, since a re-run keeps its take's ``created_at``."""
        rows = self._connect().execute(
            "SELECT record_id, id FROM jobs WHERE record_id IS NOT NULL "
            "ORDER BY created_at, updated_at, id"
        )
        return {row["record_id"]: row["id"] for row in rows}

    def reruns_with_saved_source(self) -> builtins.list[str]:
        """The done re-runs whose source session is still saved (done and labelled), oldest
        finish first: each still owes the replacement of ADR 0004."""
        rows = self._connect().execute(
            "SELECT rerun.id FROM jobs AS rerun JOIN jobs AS source ON source.id = rerun.rerun_of "
            "WHERE rerun.status = 'done' AND source.status = 'done' "
            "AND source.label IS NOT NULL ORDER BY rerun.updated_at, rerun.id"
        )
        return [row["id"] for row in rows]

    def done_reruns_of(self, source_id: str) -> builtins.list[str]:
        """The done re-runs of session ``source_id``, through the indexed ``rerun_of``."""
        rows = self._connect().execute(
            "SELECT id FROM jobs WHERE rerun_of = ? AND status = 'done' ORDER BY id", (source_id,)
        )
        return [row["id"] for row in rows]

    def link_record(self, job_id: str, record_id: str) -> None:
        """Make ``job_id`` an analysis of practice record ``record_id`` unless it names one."""
        job = self.get(job_id)
        if job is not None and "record_id" not in job.input:
            self.update(job_id, input={**job.input, "record_id": record_id})

    def submit(self, job_id: str) -> Job | None:
        """Reserve a new generation before handing work to an executor."""
        with self._transaction() as conn:
            current = self.get(job_id)
            if current is None:
                return None
            updated = current.with_updates(
                attempt=current.attempt + 1, status="queued", phase="queued", error=None,
                speaker_vector_error=None,
            )
            self._upsert_row(conn, updated)
            self._write_blob(updated)
            return updated

    def attempt_is_current(self, job_id: str, attempt: int) -> bool:
        """Report whether the job still exists and still carries ``attempt``."""
        row = self._connect().execute(
            "SELECT attempt FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
        return row is not None and row["attempt"] == attempt

    def transition(
        self, job_id: str, *, from_status: JobStatus, expect_attempt: int | None = None,
        expect_updated_at: str | None = None, **fields: Any,
    ) -> Job | None:
        """Update a job only if it is currently in ``from_status``.

        The status check and the write share one transaction, so two
        concurrent callers cannot both win the same transition (e.g. two Save
        clicks both submitting a held job's analysis), and a transition
        serialized after a delete sees the missing row instead of recreating
        the job. ``expect_attempt`` and ``expect_updated_at``, when given, must
        also match the row: a caller acting on a row it read earlier passes them
        so a write since that read (a worker's progress write keeps the status
        and the attempt) makes the transition lose. Returns the updated job, or
        None when the job is missing or any expected value differs.
        """
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT status, attempt, updated_at FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if (
                row is None
                or row["status"] != from_status
                or (expect_attempt is not None and row["attempt"] != expect_attempt)
                or (expect_updated_at is not None and row["updated_at"] != expect_updated_at)
            ):
                return None
            current = self.get(job_id)
            if current is None or current.status != from_status:
                return None
            if fields.get("status") == "error":
                fields["attempt"] = current.attempt + 1
            updated = current.with_updates(**fields)
            self._write_blob(updated)
            self._upsert_row(conn, updated)
            return updated

    def _list_where(
        self,
        *,
        kind: JobKind | None,
        status: JobStatus | None,
        label_set: bool | None,
        cursor: str | None,
    ) -> tuple[str, list[Any]]:
        """Build the shared WHERE clause + params for the descending job lists."""
        clauses: list[str] = []
        params: list[Any] = []
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if label_set is True:
            clauses.append("label IS NOT NULL")
        elif label_set is False:
            clauses.append("label IS NULL")
        if cursor:
            created_at, job_id = decode_cursor(cursor)
            clauses.append("(created_at, id) < (?, ?)")
            params.extend([created_at, job_id])
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        return where, params

    def list(
        self,
        *,
        kind: JobKind | None = None,
        status: JobStatus | None = None,
        label_set: bool | None = None,
        limit: int = 50,
        cursor: str | None = None,
        skip_read_errors: bool = False,
    ) -> tuple[list[Job], str | None]:
        where, params = self._list_where(
            kind=kind, status=status, label_set=label_set, cursor=cursor
        )
        rows = (
            self._connect()
            .execute(
                f"""
            SELECT id, created_at FROM jobs
            {where}
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
                [*params, limit + 1],
            )
            .fetchall()
        )
        jobs: list[Job] = []
        for row in rows[:limit]:
            try:
                job = self.get(row["id"])
            except (JobReadError, UnsupportedSchemaVersionError):
                if not skip_read_errors:
                    raise
                logger.warning(
                    "Skipping unreadable or unsupported-schema job %s while listing jobs.",
                    row["id"],
                    exc_info=True,
                )
                continue
            if job is not None:
                jobs.append(job)
        next_cursor = None
        if len(rows) > limit and jobs:
            last = jobs[-1]
            next_cursor = encode_cursor(last.created_at, last.id)
        return jobs, next_cursor

    def has_saved_session(self) -> bool:
        """Whether any analysis finished and was saved as a session."""
        row = (
            self._connect()
            .execute("SELECT 1 FROM jobs WHERE kind = 'analyze' AND status = 'done' LIMIT 1")
            .fetchone()
        )
        return row is not None

    def done_analysis_versions(self, *, limit: int) -> builtins.list[tuple[str, str]]:
        """The ``(id, updated_at)`` of the newest ``limit`` saved analyses, from the index alone.

        The pairs change whenever an analysis is saved, re-analyzed, relabelled or deleted, so a
        caller that derives something from those analyses can tell whether to derive it again.
        """
        where, params = self._list_where(kind="analyze", status="done", label_set=None, cursor=None)
        rows = (
            self._connect()
            .execute(
                f"""
            SELECT id, updated_at FROM jobs
            {where}
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
                [*params, limit],
            )
            .fetchall()
        )
        return [(row["id"], row["updated_at"]) for row in rows]

    def list_active(
        self, *, kind: JobKind | None = None
        # ``JobStore.list`` shadows the builtin in annotations at class scope, so
        # the return type must name the builtin explicitly (as list_session_headlines does).
    ) -> builtins.list[ActiveJobRow]:
        """Return lightweight rows for every non-terminal job (no blob reads).

        A pure index scan over ``status NOT IN (done, error)`` — the watchdog
        and startup reconcile only need id/status/attempt/updated_at to decide staleness,
        so this never opens job.json or result.json. ``held`` is non-terminal and
        is included; callers handle it specially (delete, not error).
        """
        clauses = [f"status NOT IN ({', '.join('?' * len(_TERMINAL_STATUSES))})"]
        return self._index_rows(clauses, list(_TERMINAL_STATUSES), kind)

    def list_by_status(
        self, status: JobStatus, *, kind: JobKind | None = None
    ) -> builtins.list[ActiveJobRow]:
        """Return lightweight rows (id/status/attempt/updated_at) for one status.

        A pure index scan, no blob reads — the retention sweep only needs
        id + updated_at to decide whether an errored job is old enough to
        reclaim. Mirrors :meth:`list_active` (which filters the complement).
        """
        return self._index_rows(["status = ?"], [status], kind)

    def _index_rows(
        self, clauses: builtins.list[str], params: builtins.list[Any], kind: JobKind | None
    ) -> builtins.list[ActiveJobRow]:
        """The index rows that match every clause, and ``kind`` when given; no blob reads."""
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        where = " WHERE " + " AND ".join(clauses)
        rows = (
            self._connect()
            .execute(f"SELECT id, status, attempt, updated_at FROM jobs{where}", params)
            .fetchall()
        )
        return [
            ActiveJobRow(
                id=row["id"], status=row["status"], attempt=row["attempt"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def _headline_from_row(self, row: sqlite3.Row) -> SessionHeadline | None:
        # The pre-denormalization listing went through get(), which returns
        # None for a missing blob — so an orphaned index row (crash between
        # row and blob writes, partial delete) was omitted. Keep that contract
        # with a stat; it is still far cheaper than the old read + parse.
        if not self._job_path(row["id"]).exists():
            return None
        headline_values: tuple[float | None, ...] = (
            row["headline_f0"],
            row["headline_formant_dispersion"],
            row["headline_pitch_expressiveness"],
            row["duration_seconds"],
        )
        has_analysis = True
        if all(value is None for value in headline_values):
            # Legacy / not-yet-backfilled row: the columns predate this row's
            # write (or its result carried no headline metrics). Fall back to
            # the blob so the listing matches the pre-denormalization behavior
            # exactly. `migrate --rebuild-index` populates the columns for any
            # row whose result carries headline metrics, retiring this read for
            # those rows; genuinely metric-less rows stay all-NULL and keep
            # falling back (a cheap, bounded case). Backfilled rows skip get()
            # entirely — including its blob schema_version check, which is
            # deliberate: the columns were validated when written.
            job = self.get(row["id"])
            if job is None:
                return None
            headline_values = extract_headline_values(job.result)
            has_analysis = job.result is not None
        # SESSION_HEADLINE_KEYS drives both membership and insertion order, so
        # the JSON listing matches the blob-derived headlines exactly.
        headlines = {
            key: value
            for key, value in zip(SESSION_HEADLINE_KEYS, headline_values, strict=False)
            if value is not None
        }
        return SessionHeadline(
            id=row["id"],
            label=row["label"],
            created_at=row["created_at"],
            filename=row["filename"],
            audio_path=row["audio_path"],
            headlines=headlines,
            duration_seconds=headline_values[len(SESSION_HEADLINE_KEYS)],
            analysis_method_version=json.loads(row["analysis_method_version"] or '"1"'),
            has_analysis=has_analysis,
        )

    def list_session_headlines(
        self,
        *,
        kind: JobKind | None = None,
        status: JobStatus | None = None,
        label_set: bool | None = None,
        limit: int = 50,
        cursor: str | None = None,
        skip_read_errors: bool = False,
        # ``JobStore.list`` shadows the builtin in annotations declared after it,
        # so the builtin must be named explicitly here.
    ) -> tuple[builtins.list[SessionHeadline], str | None]:
        """List session headline scalars from the denormalized columns.

        The web session list only needs four scalars per row, so this reads them
        straight from the row (no result.json parse) for backfilled rows and
        falls back to the blob only for rows whose columns are still NULL.
        """
        where, params = self._list_where(
            kind=kind, status=status, label_set=label_set, cursor=cursor
        )
        rows = (
            self._connect()
            .execute(
                f"""
            SELECT id, created_at, label, filename, audio_path,
                   headline_f0, headline_formant_dispersion,
                   headline_pitch_expressiveness, duration_seconds, analysis_method_version
            FROM jobs
            {where}
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
                [*params, limit + 1],
            )
            .fetchall()
        )
        items: list[SessionHeadline] = []
        for row in rows[:limit]:
            try:
                item = self._headline_from_row(row)
            except (JobReadError, UnsupportedSchemaVersionError):
                if not skip_read_errors:
                    raise
                logger.warning(
                    "Skipping unreadable or unsupported-schema job %s while listing headlines.",
                    row["id"],
                    exc_info=True,
                )
                continue
            if item is not None:
                items.append(item)
        next_cursor = None
        if len(rows) > limit and items:
            last = items[-1]
            next_cursor = encode_cursor(last.created_at, last.id)
        return items, next_cursor
