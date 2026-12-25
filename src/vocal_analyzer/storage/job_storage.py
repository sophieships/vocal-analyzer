"""SQLite-indexed durable job storage: connections, job blobs and artifact reclamation.

Each thread gets its own SQLite connection. The analysis worker, FastAPI
request handlers, and future migration commands may all touch the store, and
SQLite connections should not cross those thread boundaries.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from vocal_analyzer.storage import atomic, deleted_jobs
from vocal_analyzer.storage.atomic import atomic_write_text
from vocal_analyzer.storage.delete_intent import (
    clear_delete_intent,
    mark_delete_intent,
)
from vocal_analyzer.storage.job_reclamation import reclaim_orphan_job_dirs
from vocal_analyzer.storage.job_rows import (
    SCHEMA_VERSION,
    ActiveJobRow,
    Job,
    JobReadError,
    JobStatus,
    UnsupportedSchemaVersionError,
)
from vocal_analyzer.storage.job_trash import remove_job_dir
from vocal_analyzer.storage.legacy_history import legacy_session_dir, settle_legacy_history
from vocal_analyzer.storage.migrations import migrate_jobs_db
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT
from vocal_analyzer.storage.session_embeddings import (
    SESSION_EMBEDDING_FILENAME,
    SessionEmbedding,
    save_session_embedding,
)

# Compatibility alias: callers may still import/patch DEFAULT_ROOT, while the
# platform-specific value itself has one canonical definition.
DEFAULT_ROOT = DEFAULT_DATA_ROOT
BUSY_TIMEOUT_MS = 5000
logger = logging.getLogger(__name__)


class JobStorage:
    """Persist job blobs and reclaim artifacts under the SQLite write reservation."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or DEFAULT_ROOT
        self.jobs_dir = self.root / "jobs"
        self.db_path = self.root / "jobs.db"
        self._local = threading.local()
        atomic.mkdir_durable(self.jobs_dir)
        migrate_jobs_db(self._connect())

    def reading_history(self) -> list[dict[str, object]]:
        """Only the compact per-take medians, without opening any timeline blobs."""
        return [
            {"id": row[0], "timestamp": row[1], "reading": json.loads(row[2])}
            for row in self._connect().execute(
                "SELECT id, created_at, reading_vowels FROM jobs "
                "WHERE kind = 'analyze' AND status = 'done' AND reading_vowels IS NOT NULL"
            )
        ]

    def _connect(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            self.root.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA foreign_keys = ON")
            # Some SQLite builds leave a deleted row's file name and label in free pages.
            conn.execute("PRAGMA secure_delete = ON")
            self._local.conn = conn
        return conn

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

    def copy_rerun_audio(self, job_id: str, source: Path, destination: Path) -> None:
        """Remove the reserved job and any partial copy if staging fails."""
        try:
            shutil.copy2(source, destination)
        except OSError:
            self.delete(job_id)
            raise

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

    def audio_sha256(self, job: Job) -> str | None:
        """The stored audio bytes may differ from the original upload after decoding or trimming."""
        path = self.resolve_audio_path(job.id, job.audio_path)
        if path is None:
            return None
        try:
            with path.open("rb") as audio:
                return hashlib.file_digest(audio, "sha256").hexdigest()
        except FileNotFoundError:
            return None

    def rerun_audio_matches(self, job: Job, source: Job) -> bool:
        """A restored rerun can claim only the bytes verified during restore."""
        expected = job.input.get("rerun_sha256")
        return expected is None or self.audio_sha256(job) == expected == self.audio_sha256(source)

    def session_embedding_path(self, job_id: str) -> Path:
        """Return the private WeSpeaker sidecar path owned by a job."""
        return self._job_dir(job_id) / SESSION_EMBEDDING_FILENAME

    def attempt_is_current(self, job_id: str, attempt: int) -> bool:
        """Report whether the job still exists and still carries ``attempt``."""
        row = self._connect().execute("SELECT attempt FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return row is not None and row["attempt"] == attempt

    def save_session_embedding_if_current(
        self, job_id: str, attempt: int, embedding: SessionEmbedding
    ) -> bool:
        """Hold the writer reservation through the attempt check and atomic sidecar write."""
        with self._transaction():
            if not self.attempt_is_current(job_id, attempt):
                return False
            save_session_embedding(self.session_embedding_path(job_id), embedding)
        return True

    def _result_path(self, job: Job) -> Path:
        return self._job_dir(job.id) / (job.result_path or "result.json")

    def _write_blob(self, job: Job) -> None:
        # Both files go through atomic_write_text (tmp + fsync + os.replace +
        # directory fsync, tmp cleanup on failure), so job.json never points at
        # a truncated result.json (a JobReadError on next read).
        job_dir = self._job_dir(job.id)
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

    def delete_if_status(self, job_id: str, status: JobStatus, *, by_user: bool = False) -> bool:
        """Guard against concurrent Save or retry. A user deleting a saved recording also
        cancels unfinished replacements in the same transaction as the source deletion.
        """
        return self._delete_row_first(
            job_id, status, remember=by_user, cancel_reruns=by_user and status == "done"
        )

    def delete_if_unchanged(self, row: ActiveJobRow) -> bool:
        """Delete the scanned job and its artifacts if its index row still matches."""
        return self._delete_row_first(
            row.id,
            row.status,
            remember=False,
            cancel_reruns=False,
            unchanged=(row.attempt, row.updated_at),
        )

    def get(self, job_id: str) -> Job | None:
        # A blob can predate its row commit or survive a committed deletion.
        row = self._connect().execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        return self.read_job_blob(job_id)

    def read_job_blob(self, job_id: str, *, include_result: bool = True) -> Job | None:
        """Bypass the index only for a rebuild or after checking the row in a transaction."""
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

    def was_deleted(self, job_id: str) -> bool:
        """A missing job alone is insufficient evidence to erase a saved reference."""
        row = self._connect().execute(
            "SELECT 1 FROM deleted_jobs d WHERE d.id = ? "
            "AND NOT EXISTS (SELECT 1 FROM jobs WHERE id = d.id)",
            (job_id,),
        )
        return row.fetchone() is not None

    def delete(self, job_id: str, *, remember: bool = False) -> bool:
        """Retire one job without canceling its successors."""
        return self._delete_row_first(job_id, None, remember=remember, cancel_reruns=False)

    def _pending_reruns(self, conn: sqlite3.Connection, job_id: str) -> Iterator[str]:
        # A successor can also have siblings still working on the retired original.
        owner = self.read_job_blob(job_id, include_result=False)
        if owner is None:
            return
        original = owner.input.get("rerun_of") if owner.inherited_source else None
        rows = conn.execute(
            "SELECT id FROM jobs WHERE rerun_of = ? OR "
            "(rerun_of = ? AND NOT EXISTS (SELECT 1 FROM jobs WHERE id = ?))",
            (job_id, original, original),
        )
        for (pending_id,) in rows:
            pending = self.read_job_blob(pending_id, include_result=False)
            if pending is None or pending.input.get("rerun_state") != "pending":
                continue
            if self.rerun_audio_matches(pending, owner):
                yield pending_id

    def _delete_row_first(
        self,
        job_id: str,
        status: JobStatus | None,
        *,
        remember: bool,
        cancel_reruns: bool,
        unchanged: tuple[int, str] | None = None,
    ) -> bool:
        attempt, updated_at = unchanged or (None, None)
        retired: list[str] = []
        try:
            with self._transaction() as conn:
                if not conn.execute(
                    "DELETE FROM jobs WHERE id = ? AND (? IS NULL OR status = ?) "
                    "AND (? IS NULL OR (attempt = ? AND updated_at = ?))",
                    (job_id, status, status, attempt, attempt, updated_at),
                ).rowcount:
                    return False
                retired.append(job_id)
                if cancel_reruns:
                    retired.extend(self._pending_reruns(conn, job_id))
                    conn.executemany("DELETE FROM jobs WHERE id = ?", ((i,) for i in retired[1:]))
                for identity in retired:
                    mark_delete_intent(self._job_dir(identity))
                    if remember:
                        deleted_jobs.remember(conn, identity)
                    reason = "deleted" if identity == job_id else "canceled"
                    atomic_write_text(self.deletion_receipt(identity), reason)
        except BaseException:
            for identity in retired:
                clear_delete_intent(self._job_dir(identity))
                with contextlib.suppress(OSError):
                    self.deletion_receipt(identity).unlink(missing_ok=True)
            raise
        # The sweep recovers directories stranded after the row commit.
        for identity in retired:
            self._remove_job_dir(self._job_dir(identity))
            if legacy_dir := legacy_session_dir(self.root, identity):
                self._remove_job_dir(legacy_dir)
        self.settle_legacy_history()
        self._empty_write_ahead_log()
        return True

    def _empty_write_ahead_log(self) -> None:
        """Drop the earlier page copies in ``jobs.db-wal``, which still name deleted jobs.

        Another connection's open read or write blocks this. It then gives up at once, so
        a delete never waits for it, and the next delete or orphan sweep tries again.
        """
        conn = self._connect()
        try:
            conn.execute("PRAGMA busy_timeout = 0")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        except sqlite3.Error:
            logger.warning("Could not empty the jobs.db write-ahead log.", exc_info=True)
        finally:
            conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")

    def deletion_receipt(self, job_id: str) -> Path:
        return self.root / "deleted-jobs" / job_id

    def settle_legacy_history(self) -> set[str] | None:
        """Run :func:`settle_legacy_history`; None when it failed.

        Deletes call it after their row commit: a row a failure leaves behind
        has a receipt, so ``migrate --rebuild-index`` skips it.
        """
        try:
            with self._transaction() as conn:
                return settle_legacy_history(
                    self.root / "history.json",
                    is_live=lambda job_id: (
                        conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone()
                        is not None
                    ),
                    is_deleted=lambda job_id: self.deletion_receipt(job_id).exists(),
                )
        except (OSError, ValueError, sqlite3.Error):
            logger.warning("Could not settle history.json.", exc_info=True)
            return None

    def _remove_job_dir(self, job_dir: Path) -> None:
        remove_job_dir(job_dir, self._row_exists)

    def _row_exists(self, job_id: str) -> bool:
        """Whether ``job_id`` has a row, read under the write reservation.

        A plain read would not wait for a concurrent create()'s open
        transaction, and the trash re-check could rmtree the new job's files
        in the moment before its row commits.
        """
        with self._transaction() as conn:
            row = conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return row is not None

    def sweep_orphan_job_dirs(self) -> None:
        """Reclaim artifacts left by committed deletions."""
        reclaim_orphan_job_dirs(
            self.root,
            self.jobs_dir,
            self.settle_legacy_history(),
            transaction=self._transaction,
            row_exists=self._row_exists,
            remove_orphan=self._remove_job_dir,
        )
        self._empty_write_ahead_log()
