"""SQLite-indexed durable job storage.

Each thread gets its own SQLite connection. The analysis worker, FastAPI
request handlers, and future migration commands may all touch the store, and
SQLite connections should not cross those thread boundaries.
"""

from __future__ import annotations

import builtins
import contextlib
import json
import logging
import re
import shutil
import sqlite3
import threading
import uuid
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal

from vocal_analyzer.storage.atomic import atomic_write_text
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT
from vocal_analyzer.storage.session_embeddings import SESSION_EMBEDDING_FILENAME
from vocal_analyzer.summaries.evidence_tiers import SESSION_HEADLINE_KEYS

SCHEMA_VERSION = "2"
# Compatibility alias: callers may still import/patch DEFAULT_ROOT, while the
# platform-specific value itself has one canonical definition.
DEFAULT_ROOT = DEFAULT_DATA_ROOT
logger = logging.getLogger(__name__)

# Deferred-cleanup naming. A directory being removed is first renamed to
# ``<id>.deleting-<nonce>`` — the exact suffix shape below, so trash detection
# never misreads an unlucky caller-provided id; ``.delete-intent`` is touched
# inside a job directory by delete() before its row commit, so a rowless
# directory is reclaimed only with positive evidence that a delete produced
# it (a lost index has no markers and is therefore never swept);
# ``.delete-tombstones`` is the staging queue retired by the row-first delete
# redesign, reclaimed restore-aware on upgrade.
_TRASH_INFIX = ".deleting-"
_TRASH_SUFFIX_RE = re.compile(r"\.deleting-[0-9a-f]{8}$")
_DELETE_INTENT_FILENAME = ".delete-intent"
_LEGACY_TOMBSTONE_DIRNAME = ".delete-tombstones"


def _legacy_tombstone_job_id(name: str) -> str | None:
    """Decode ``v1-<nonce>-<urlsafe-b64 id>`` tombstone names; None if not one."""
    try:
        version, token, encoded = name.split("-", 2)
    except ValueError:
        return None
    if version != "v1" or len(token) != 32 or not encoded:
        return None
    if any(char not in "0123456789abcdef" for char in token):
        return None
    try:
        padding = "=" * (-len(encoded) % 4)
        return urlsafe_b64decode(encoded + padding).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None


def read_legacy_history(path: Path) -> list[dict]:
    """Read the pre-jobs-store ``history.json`` session list (empty if absent)."""
    if not path.exists() or not path.read_text().strip():
        return []
    payload = json.loads(path.read_text())
    if not isinstance(payload, list):
        raise ValueError(f"{path} must contain a JSON list")
    return [dict(row) for row in payload if isinstance(row, dict)]


def _dir_entries(directory: Path) -> tuple[Path, ...]:
    """List a directory the sweep may find absent; unreadable ones are skipped."""
    try:
        return tuple(directory.iterdir())
    except FileNotFoundError:
        return ()
    except OSError:
        logger.warning("Could not inspect %s.", directory, exc_info=True)
        return ()


# Denormalized session-listing headline scalars, cached on each row so the web
# session list can skip reading + json-parsing result.json per session.
# SESSION_HEADLINE_KEYS (summaries.evidence_tiers) names the metrics in a listing
# item's "headlines" dict; duration_seconds rides along as a fourth cached scalar but is a top-level
# listing field, not a headline. The metric keys and the columns line up
# positionally. Values are floats end-to-end (MetricDisplay.value is
# float | None), so the REAL columns round-trip them unchanged and the cached
# fast path agrees with the blob fallback (rows written before the columns
# existed).
_HEADLINE_METRIC_KEYS: Final = (*SESSION_HEADLINE_KEYS, "duration_seconds")
_HEADLINE_COLUMNS: Final = (
    "headline_f0",
    "headline_formant_dispersion",
    "headline_pitch_expressiveness",
    "duration_seconds",
)


def _extract_headline_values(result: dict[str, Any] | None) -> tuple[float | None, ...]:
    """Pluck the denormalized headline scalars from a result blob, in column order.

    Returns all-``None`` when the result is absent or carries no metrics list;
    otherwise ``None`` in each position whose metric (or value) is missing. The
    same extraction feeds the write-time columns and the blob fallback, so the
    listing is identical whichever path serves it.
    """
    raw_metrics = (result or {}).get("metrics")
    metrics = raw_metrics if isinstance(raw_metrics, list) else []
    by_key = {m.get("key"): m for m in metrics if isinstance(m, dict)}
    values: list[float | None] = []
    for key in _HEADLINE_METRIC_KEYS:
        entry = by_key.get(key)
        value = entry.get("value") if isinstance(entry, dict) else None
        values.append(value)
    return tuple(values)

JobKind = Literal["analyze"]
# "held": the audio is finalized and durable but analysis is deliberately not
# submitted — a realtime take waiting on the user's Save/Discard decision.
# Abandoned holds are DELETED (job + WAV) by the watchdog sweep and the
# startup reconcile — erroring them would strand audio no API path can
# remove. Save responds with 404 after that, and the client degrades to a
# summary-only record.
JobStatus = Literal["queued", "held", "transcribing", "analyzing", "done", "error"]


class UnsupportedSchemaVersionError(Exception):
    """A persisted job carries a schema_version this code cannot read."""

    def __init__(self, found: str, expected: str) -> None:
        super().__init__(
            f"Unsupported schema_version {found!r}; this build understands {expected!r}",
        )
        self.found = found
        self.expected = expected


class JobReadError(OSError):
    """A persisted job blob exists but cannot be read as a valid job."""

    def __init__(self, job_id: str, path: Path, message: str) -> None:
        super().__init__(f"Failed to read job {job_id!r} from {path}: {message}")
        self.job_id = job_id
        self.path = path


def encode_cursor(created_at: str, job_id: str) -> str:
    """Encode a stable value cursor for descending job lists."""
    token = f"{created_at}|{job_id}".encode()
    return urlsafe_b64encode(token).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """Decode a cursor produced by :func:`encode_cursor`."""
    padded = cursor + ("=" * (-len(cursor) % 4))
    created_at, job_id = urlsafe_b64decode(padded.encode()).decode().split("|", 1)
    return created_at, job_id


@dataclass(frozen=True)
class Job:
    id: str
    kind: JobKind
    status: JobStatus
    phase: str
    message: str | None
    created_at: str
    updated_at: str
    input: dict[str, Any]
    result: dict[str, Any] | None = None
    result_path: str | None = None
    error: dict[str, Any] | None = None
    audio_path: str | None = None
    label: str | None = None
    filename: str | None = None
    attempt: int = 0
    schema_version: str = SCHEMA_VERSION

    @classmethod
    def new(
        cls,
        *,
        id: str | None = None,
        kind: JobKind = "analyze",
        input: dict[str, Any] | None = None,
        audio_path: str | None = None,
        filename: str | None = None,
        label: str | None = None,
    ) -> Job:
        now = datetime.now(UTC).isoformat()
        return cls(
            id=id or uuid.uuid4().hex,
            kind=kind,
            status="queued",
            phase="queued",
            message="Queued for analysis",
            created_at=now,
            updated_at=now,
            input=input or {},
            audio_path=audio_path,
            filename=filename,
            label=label,
        )

    def with_updates(self, **fields: Any) -> Job:
        fields.setdefault("updated_at", datetime.now(UTC).isoformat())
        return replace(self, **fields)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "attempt": self.attempt,
            "kind": self.kind,
            "status": self.status,
            "phase": self.phase,
            "message": self.message,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "input": self.input,
            "result_path": self.result_path,
            "error": self.error,
            "audio_path": self.audio_path,
            "label": self.label,
            "filename": self.filename,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Job:
        found = data.get("schema_version")
        if found != SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                found=str(found),
                expected=SCHEMA_VERSION,
            )
        return cls(
            id=str(data["id"]),
            attempt=int(data.get("attempt", 0)),
            kind=data["kind"],
            status=data["status"],
            phase=str(data.get("phase") or data["status"]),
            message=data.get("message"),
            created_at=str(data["created_at"]),
            updated_at=str(data["updated_at"]),
            input=dict(data.get("input") or {}),
            result=None,
            result_path=data.get("result_path"),
            error=data.get("error"),
            audio_path=data.get("audio_path"),
            label=data.get("label"),
            filename=data.get("filename"),
            schema_version=str(found),
        )


#: Statuses a job never leaves. The watchdog/reconcile sweeps only care about
#: the complement (queued/held/transcribing/analyzing), so ``list_active`` filters
#: on ``status NOT IN`` these — a pure index scan with zero blob reads.
_TERMINAL_STATUSES: Final = ("done", "error")


@dataclass(frozen=True)
class ActiveJobRow:
    """A non-terminal job's index row: id/status/updated_at, no blob read.

    The watchdog sweep needs exactly these three scalars to decide whether a
    heartbeat is stale; reading the full job.json + result.json per row (as
    ``list`` does via ``get``) is what made the sweep an O(N) blob scan on the
    event loop. :meth:`JobStore.list_active` returns these straight off the
    covering index instead.
    """

    id: str
    status: JobStatus
    updated_at: str


@dataclass(frozen=True)
class SessionHeadline:
    """A saved session's listing row: metadata + denormalized headline scalars.

    ``headlines`` maps :data:`SESSION_HEADLINE_KEYS` keys to their values,
    omitting any that are absent, in the same order the web listing emits them.
    Only :meth:`JobStore._headline_from_row` constructs instances, which is what
    keeps that key-set/ordering contract honest.
    """

    id: str
    label: str | None
    created_at: str
    filename: str | None
    audio_path: str | None
    headlines: dict[str, float]
    duration_seconds: float | None
    analysis_method_version: str | dict[str, str] = "1"


class JobStore:
    """SQLite index plus JSON job blobs under ``jobs/<id>/``."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or DEFAULT_ROOT
        self.jobs_dir = self.root / "jobs"
        self.db_path = self.root / "jobs.db"
        self._local = threading.local()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            self.root.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA foreign_keys = ON")
            self._local.conn = conn
        return conn

    def _ensure_schema(self) -> None:
        conn = self._connect()
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                phase TEXT NOT NULL,
                message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                label TEXT,
                audio_path TEXT,
                filename TEXT,
                error_code TEXT,
                schema_version TEXT NOT NULL DEFAULT '2'
            );
            CREATE INDEX IF NOT EXISTS idx_jobs_kind_status_created
                ON jobs (kind, status, created_at DESC, id DESC);
            CREATE INDEX IF NOT EXISTS idx_jobs_kind_status_label_created
                ON jobs (kind, status, created_at DESC, id DESC)
                WHERE label IS NOT NULL;
            CREATE INDEX IF NOT EXISTS idx_jobs_schema_version
                ON jobs (schema_version);
            """
        )
        # Denormalized headline columns evolve the index in place: there is no
        # incremental migration framework, and SCHEMA_VERSION tracks the *blob*
        # format (stamped into every job/result blob), not the SQLite index, so
        # it must not move here. Add each column only when missing so opening an
        # older jobs.db self-heals; the columns stay NULL until a row is next
        # written or `migrate --rebuild-index` backfills them.
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
        if "attempt" not in existing:
            conn.execute("ALTER TABLE jobs ADD COLUMN attempt INTEGER NOT NULL DEFAULT 0")
        for column in _HEADLINE_COLUMNS:
            if column not in existing:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} REAL")
        if "analysis_method_version" not in existing:
            conn.execute("ALTER TABLE jobs ADD COLUMN analysis_method_version TEXT")
        conn.commit()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            # IMMEDIATE takes SQLite's cross-process writer reservation up
            # front. Deletes, status transitions, and the orphan sweep all use
            # this same context, so their row checks and row writes cannot
            # interleave across threads or processes.
            conn.execute("BEGIN IMMEDIATE")
            yield conn
        except Exception:
            conn.rollback()
            raise
        else:
            try:
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def _job_dir(self, job_id: str) -> Path:
        return self.jobs_dir / job_id

    def _job_path(self, job_id: str) -> Path:
        return self._job_dir(job_id) / "job.json"

    def artifact_path(self, job_id: str, filename: str) -> Path:
        """Return the durable audio sidecar path for a job."""
        suffix = Path(filename).suffix or ".audio"
        return self._job_dir(job_id) / f"audio{suffix}"

    def stored_audio_path(self, path: Path) -> str:
        """Return the ``audio_path`` value to persist for an audio file under the root.

        The value is relative to the data folder so a copied or moved folder
        still resolves its recordings.
        """
        return path.relative_to(self.root).as_posix()

    def resolve_audio_path(self, job_id: str, audio_path: str | None) -> Path | None:
        """Return the existing audio file a job's stored ``audio_path`` names, if any.

        Rows written before paths were stored relative hold an absolute path
        under whichever data folder wrote them. Such a path is re-rooted from
        the folder segment that precedes the job id (``jobs/<id>/...`` or the
        migrated ``sessions/<id>/...``) so it still resolves after the folder
        moves. Only files inside this store's root are returned.
        """
        if not audio_path:
            return None
        stored = Path(audio_path)
        # Joining an absolute path onto the root yields the absolute path itself.
        candidates = [self.root / stored]
        parts = stored.parts
        if stored.is_absolute() and job_id in parts[2:]:
            candidates.insert(0, self.root.joinpath(*parts[parts.index(job_id, 2) - 1 :]))
        root = self.root.resolve()
        for candidate in candidates:
            try:
                if candidate.resolve().is_relative_to(root) and candidate.is_file():
                    return candidate
            except OSError:
                continue
        return None

    def session_embedding_path(self, job_id: str) -> Path:
        """Return the private WeSpeaker sidecar path owned by a job."""
        return self._job_dir(job_id) / SESSION_EMBEDDING_FILENAME

    def _result_path(self, job: Job) -> Path:
        return self._job_dir(job.id) / (job.result_path or "result.json")

    def _write_blob(self, job: Job) -> None:
        # Both files go through atomic_write_text (tmp + fsync + os.replace, with
        # tmp cleanup on failure). The bare write_text + os.replace used before
        # could land the rename before the data on power loss, leaving job.json
        # pointing at a truncated result.json (a JobReadError on next read).
        job_dir = self._job_dir(job.id)
        job_dir.mkdir(parents=True, exist_ok=True)
        job_to_write = job
        if job.result is not None:
            result_path = "result.json"
            result_payload = {**job.result, "schema_version": SCHEMA_VERSION}
            atomic_write_text(
                job_dir / result_path,
                json.dumps(result_payload, indent=2, sort_keys=True),
            )
            job_to_write = job.with_updates(
                result=None,
                result_path=result_path,
                updated_at=job.updated_at,
            )
        atomic_write_text(
            self._job_path(job.id),
            json.dumps(job_to_write.to_dict(), indent=2, sort_keys=True),
        )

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
        if job.result is not None:
            columns += (*_HEADLINE_COLUMNS, "analysis_method_version")
            analysis = job.result.get("analysis")
            versions = (
                analysis.get("analysis_method_version", "1") if isinstance(analysis, dict) else "1"
            )
            values += (*_extract_headline_values(job.result), json.dumps(versions))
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

    def submit(self, job_id: str) -> Job | None:
        """Reserve a new generation before handing work to an executor."""
        with self._transaction() as conn:
            current = self.get(job_id)
            if current is None:
                return None
            updated = current.with_updates(
                attempt=current.attempt + 1, status="queued", phase="queued", error=None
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

    def transition(self, job_id: str, *, from_status: JobStatus, **fields: Any) -> Job | None:
        """Update a job only if it is currently in ``from_status``.

        The status check and the write share one transaction, so two
        concurrent callers cannot both win the same transition (e.g. two Save
        clicks both submitting a held job's analysis), and a transition
        serialized after a delete sees the missing row instead of recreating
        the job. Returns the updated job, or None when the job is missing or
        not in ``from_status``.
        """
        with self._transaction() as conn:
            row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None or row["status"] != from_status:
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

    def delete_if_status(self, job_id: str, status: JobStatus) -> bool:
        """Delete a job (row + on-disk artifacts) only if it still has ``status``.

        Used by the sweeps (held-take watchdog/reconcile, errored retention): a
        concurrent submit (Save/retry) may have just transitioned the job out
        of ``status``, and deleting it then would pull the audio out from under
        a queued analysis — hence the status-guarded row DELETE. The row commit
        happens before any filesystem work (see :meth:`delete`), so the
        directory is only touched for a job this call actually deleted.
        """
        job_dir = self._job_dir(job_id)
        self._mark_delete_intent(job_dir)
        try:
            with self._transaction() as conn:
                deleted = conn.execute(
                    "DELETE FROM jobs WHERE id = ? AND status = ?",
                    (job_id, status),
                ).rowcount
                if deleted:
                    receipt = self.deletion_receipt(job_id)
                    receipt.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_text(receipt, "deleted")
        except BaseException:
            self._clear_delete_intent(job_dir)
            raise
        if deleted == 0:
            self._clear_delete_intent(job_dir)
            return False
        self._remove_job_dir(job_dir)
        self._remove_legacy_session_dir(job_id)
        return True

    def get(self, job_id: str) -> Job | None:
        # The index row is the source of truth for existence: a directory
        # without a row is crash residue from a row-first delete (invisible
        # here and reclaimed by sweep_orphan_job_dirs), and a create()'s blob
        # only becomes readable once its row commits.
        row = self._connect().execute(
            "SELECT 1 FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if row is None:
            return None
        return self.read_job_blob(job_id)

    def read_job_blob(self, job_id: str, *, include_result: bool = True) -> Job | None:
        """Read a job blob straight from disk, bypassing the index row.

        Only for ``migrate --rebuild-index``, which reconstructs rows from
        blobs into a fresh database; every other reader must go through
        :meth:`get` so rowless crash residue stays invisible.
        """
        path = self._job_path(job_id)
        if not path.exists():
            return None
        try:
            job = Job.from_dict(json.loads(path.read_text()))
        except UnsupportedSchemaVersionError:
            raise
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise JobReadError(job_id, path, str(exc)) from exc
        if job.result_path is None or not include_result:
            return job
        result_path = self._result_path(job)
        try:
            result_payload = json.loads(result_path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise JobReadError(job_id, result_path, str(exc)) from exc
        if not isinstance(result_payload, dict):
            raise JobReadError(job_id, result_path, "result payload must be an object")
        found = result_payload.pop("schema_version", None)
        if found != SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                found=str(found),
                expected=SCHEMA_VERSION,
            )
        return job.with_updates(result=result_payload, updated_at=job.updated_at)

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

    def list_active(
        self, *, kind: JobKind | None = None
        # ``JobStore.list`` shadows the builtin in annotations at class scope, so
        # the return type must name the builtin explicitly (as list_session_headlines does).
    ) -> builtins.list[ActiveJobRow]:
        """Return lightweight rows for every non-terminal job (no blob reads).

        A pure index scan over ``status NOT IN (done, error)`` — the watchdog
        and startup reconcile only need id/status/updated_at to decide staleness,
        so this never opens job.json or result.json. ``held`` is non-terminal and
        is included; callers handle it specially (delete, not error).
        """
        clauses = [f"status NOT IN ({', '.join('?' * len(_TERMINAL_STATUSES))})"]
        params: list[Any] = list(_TERMINAL_STATUSES)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        where = " WHERE " + " AND ".join(clauses)
        rows = (
            self._connect()
            .execute(f"SELECT id, status, updated_at FROM jobs{where}", params)
            .fetchall()
        )
        return [
            ActiveJobRow(id=row["id"], status=row["status"], updated_at=row["updated_at"])
            for row in rows
        ]

    def list_by_status(
        self, status: JobStatus, *, kind: JobKind | None = None
    ) -> builtins.list[ActiveJobRow]:
        """Return lightweight rows (id/status/updated_at) for one status.

        A pure index scan, no blob reads — the retention sweep only needs
        id + updated_at to decide whether an errored job is old enough to
        reclaim. Mirrors :meth:`list_active` (which filters the complement).
        """
        clauses = ["status = ?"]
        params: list[Any] = [status]
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        where = " WHERE " + " AND ".join(clauses)
        rows = (
            self._connect()
            .execute(f"SELECT id, status, updated_at FROM jobs{where}", params)
            .fetchall()
        )
        return [
            ActiveJobRow(id=row["id"], status=row["status"], updated_at=row["updated_at"])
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
            headline_values = _extract_headline_values(job.result)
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

    def delete(self, job_id: str) -> bool:
        """Delete a job's index row, then reclaim its directory.

        The row delete commits before any filesystem work, so a crash or a
        failed ``rmtree`` leaves at most a directory with no index row —
        invisible to every reader (listing and reads are row-driven) and
        reclaimed by :meth:`sweep_orphan_job_dirs`. A database failure leaves
        the job fully intact.
        """
        job_dir = self._job_dir(job_id)
        self._mark_delete_intent(job_dir)
        try:
            with self._transaction() as conn:
                deleted = conn.execute(
                    "DELETE FROM jobs WHERE id = ?", (job_id,)
                ).rowcount
                if deleted:
                    receipt = self.deletion_receipt(job_id)
                    receipt.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_text(receipt, "deleted")
        except BaseException:
            self._clear_delete_intent(job_dir)
            raise
        if deleted == 0:
            # No row: nothing was deleted. A leftover orphan directory (crash
            # residue) is the sweep's job — never destroy artifacts for a job
            # this call did not delete.
            self._clear_delete_intent(job_dir)
            return False
        self._remove_job_dir(job_dir)
        self._remove_legacy_session_dir(job_id)
        return True

    def deletion_receipt(self, job_id: str) -> Path:
        return self.root / "deleted-jobs" / job_id

    def _remove_legacy_session_dir(self, job_id: str) -> None:
        """Reclaim a migrated session's audio under ``sessions/<id>/``.

        Sessions imported by ``migrate`` keep their audio there rather than in
        the job directory, so deleting the job has to remove both. The parent
        check keeps a crafted id from resolving outside ``sessions/``.
        """
        legacy_dir = self.root / "sessions" / job_id
        if legacy_dir.resolve().parent == (self.root / "sessions").resolve():
            self._remove_job_dir(legacy_dir)

    def _mark_delete_intent(self, job_dir: Path) -> None:
        # Positive evidence for the sweep: only a directory a delete actually
        # touched may ever be reclaimed rowless. Written before the row
        # commit so the crash window between commit and rename still leaves
        # the marker; cleared again on every failure path so an aborted
        # delete cannot pre-doom a live job.
        with contextlib.suppress(OSError):
            (job_dir / _DELETE_INTENT_FILENAME).touch()

    def _clear_delete_intent(self, job_dir: Path) -> None:
        with contextlib.suppress(OSError):
            (job_dir / _DELETE_INTENT_FILENAME).unlink(missing_ok=True)

    def _remove_job_dir(self, job_dir: Path) -> None:
        """Move a reclaimed directory aside, re-check the row, then remove it.

        The rename-then-recheck closes the window between a committed row
        delete and the (potentially slow) ``rmtree``: if a ``create`` claimed
        the same id again in that window, the row exists again by the time we
        look, and the directory is handed back instead of destroyed. Trash
        names cannot collide with job ids (ids never contain a dot), and
        half-finished trash is reclaimed unconditionally by the sweep.
        """
        trash = job_dir.with_name(job_dir.name + _TRASH_INFIX + uuid.uuid4().hex[:8])
        try:
            job_dir.rename(trash)
        except FileNotFoundError:
            return
        except OSError:
            logger.warning(
                "Deferred cleanup of deleted job artifacts at %s; the orphan "
                "sweep will retry.",
                job_dir,
                exc_info=True,
            )
            return
        # The re-check takes the write reservation: a plain read would not
        # wait for a concurrent create()'s open transaction, and could rmtree
        # the new job's files in the moment before its row commits.
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT 1 FROM jobs WHERE id = ?", (job_dir.name,)
            ).fetchone()
        if row is not None:
            # The id was re-created between the row delete and the rename.
            # Hand the directory back (and clear the intent marker so an
            # aborted delete cannot pre-doom the recreated job); if the new
            # job already recreated its own directory the rename fails and
            # the moved copy is stale trash for the sweep.
            try:
                trash.rename(job_dir)
                self._clear_delete_intent(job_dir)
            except OSError:
                logger.warning(
                    "Job %s was recreated mid-cleanup; leaving the stale copy "
                    "at %s for the orphan sweep.",
                    job_dir.name,
                    trash,
                )
            return
        self._remove_trash(trash)

    def _remove_trash(self, path: Path) -> None:
        try:
            shutil.rmtree(path)
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning(
                "Deferred cleanup of %s; the orphan sweep will retry.",
                path,
                exc_info=True,
            )

    def sweep_orphan_job_dirs(self) -> None:
        """Reclaim job artifacts that positively cannot belong to a live job.

        Four kinds of entry are reclaimed, each on its own evidence:

        - ``<id>.deleting-<nonce>`` trash under ``jobs/`` or ``sessions/``
          (the exact suffix shape, and only when no row exists under the full
          name): a delete moved it aside and crashed before finishing its
          ``rmtree``.
        - a rowless directory carrying the ``.delete-intent`` marker that
          ``delete()``/``delete_if_status()`` touch before their row commit:
          the crash window between commit and rename. The marker is the
          entire orphan test — a lost/deleted ``jobs.db`` leaves unmarked
          directories, which are categorically never swept (recoverable via
          ``migrate --rebuild-index``), no matter how the counts compare.
          In-flight uploads are likewise unmarked and untouched. Residue a
          delete never touched (a ``create`` that crashed before its row
          commit) stays on disk, invisible behind the row-gated readers.
        - the retired ``.delete-tombstones`` staging queue from installs that
          predate row-first deletion (restore-aware; see
          :meth:`_reclaim_legacy_tombstones`) — deferred entirely while the
          index has no rows, since its restore decisions need those rows.
        - ``deleted-jobs/<id>`` receipts once nothing is left that
          ``migrate --rebuild-index`` could re-index under that id: no
          ``jobs/<id>`` directory and no ``history.json`` row. Receipts are
          kept while ``history.json`` cannot be read.

        The scan runs inside one IMMEDIATE transaction so it cannot
        interleave with an in-flight write transaction; removals happen after
        it, each re-checking the row (:meth:`_remove_job_dir`) so a same-id
        recreation is handed its directory back.
        """
        legacy_queue = self.jobs_dir / _LEGACY_TOMBSTONE_DIRNAME
        history_ids = self._legacy_history_ids()
        with self._transaction() as conn:
            try:
                entries = tuple(self.jobs_dir.iterdir())
            except OSError:
                logger.warning("Could not inspect the jobs directory.", exc_info=True)
                return
            trash = [
                path
                for path in (*entries, *_dir_entries(self.root / "sessions"))
                if path.is_dir()
                and _TRASH_SUFFIX_RE.search(path.name)
                and conn.execute(
                    "SELECT 1 FROM jobs WHERE id = ?", (path.name,)
                ).fetchone()
                is None
            ]
            orphans = [
                path
                for path in entries
                if path.is_dir()
                and not _TRASH_SUFFIX_RE.search(path.name)
                and path.name != _LEGACY_TOMBSTONE_DIRNAME
                and (path / _DELETE_INTENT_FILENAME).exists()
                and conn.execute(
                    "SELECT 1 FROM jobs WHERE id = ?", (path.name,)
                ).fetchone()
                is None
            ]
            index_rows = int(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
            if history_ids is not None:
                # Inside the transaction, so a create() or delete() of the
                # same id cannot land between the directory check and the
                # unlink.
                for receipt in _dir_entries(self.root / "deleted-jobs"):
                    if receipt.name in history_ids or (self.jobs_dir / receipt.name).exists():
                        continue
                    with contextlib.suppress(OSError):
                        receipt.unlink()
        for path in trash:
            self._remove_trash(path)
        if legacy_queue.is_dir():
            try:
                queue_has_entries = any(legacy_queue.iterdir())
            except OSError:
                queue_has_entries = False
            if not queue_has_entries:
                # main created this dir unconditionally, so every upgrader
                # has an empty one; removing it needs no restore decisions.
                with contextlib.suppress(OSError):
                    legacy_queue.rmdir()
            elif index_rows == 0:
                logger.error(
                    "Deferring legacy deletion-queue reclaim: the index has "
                    "no rows to base restore decisions on. If jobs.db was "
                    "lost, run 'vocal-analyzer migrate --rebuild-index'."
                )
            else:
                self._reclaim_legacy_tombstones(legacy_queue)
        for path in orphans:
            self._remove_job_dir(path)

    def _legacy_history_ids(self) -> set[str] | None:
        """Session ids ``migrate --rebuild-index`` would re-index from ``history.json``."""
        path = self.root / "history.json"
        try:
            rows = read_legacy_history(path)
        except (OSError, ValueError):
            logger.warning(
                "Keeping deletion receipts: could not read %s.", path, exc_info=True
            )
            return None
        return {row["id"] for row in rows if isinstance(row.get("id"), str)}

    def _reclaim_legacy_tombstones(self, queue: Path) -> None:
        """One-time migration for the retired ``.delete-tombstones`` queue.

        Installs that predate row-first deletion renamed job directories into
        this queue while deleting. An entry whose job row still exists and
        whose live directory is missing is an interrupted pre-upgrade delete
        — its rename is undone so the indexed job keeps its only copy of the
        artifacts. Every other entry belongs to a delete whose row commit
        succeeded; it is removed, and the queue directory itself goes once
        empty.
        """
        try:
            entries = tuple(queue.iterdir())
        except OSError:
            logger.warning("Could not inspect the retired deletion queue.", exc_info=True)
            return
        for path in entries:
            job_id = _legacy_tombstone_job_id(path.name)
            if job_id is not None:
                row = self._connect().execute(
                    "SELECT 1 FROM jobs WHERE id = ?", (job_id,)
                ).fetchone()
                job_dir = self._job_dir(job_id)
                if row is not None and not job_dir.exists():
                    try:
                        path.rename(job_dir)
                        logger.warning(
                            "Restored job %s from the retired deletion queue "
                            "(a pre-upgrade delete never committed).",
                            job_id,
                        )
                        continue
                    except OSError:
                        logger.warning(
                            "Could not restore %s from the retired deletion "
                            "queue; leaving it in place.",
                            job_id,
                            exc_info=True,
                        )
                        continue
            self._remove_trash(path)
        with contextlib.suppress(OSError):
            queue.rmdir()
