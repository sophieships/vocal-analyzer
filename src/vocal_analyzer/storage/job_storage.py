"""SQLite-indexed durable job storage: connections, job blobs and artifact reclamation.

Each thread gets its own SQLite connection. The analysis worker, FastAPI
request handlers, and future migration commands may all touch the store, and
SQLite connections should not cross those thread boundaries.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from vocal_analyzer.storage import atomic, deleted_jobs
from vocal_analyzer.storage.atomic import atomic_write_text
from vocal_analyzer.storage.delete_intent import (
    DELETE_INTENT_FILENAME,
    clear_delete_intent,
    mark_delete_intent,
)
from vocal_analyzer.storage.job_rows import (
    SCHEMA_VERSION,
    ActiveJobRow,
    Job,
    JobReadError,
    JobStatus,
    UnsupportedSchemaVersionError,
)
from vocal_analyzer.storage.job_trash import (
    LEGACY_TOMBSTONE_DIRNAME,
    TRASH_SUFFIX_RE,
    reclaim_legacy_tombstones,
    remove_job_dir,
    remove_trash,
)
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
logger = logging.getLogger(__name__)


def _dir_entries(directory: Path) -> tuple[Path, ...]:
    """List a directory the sweep may find absent; unreadable ones are skipped."""
    try:
        return tuple(directory.iterdir())
    except FileNotFoundError:
        return ()
    except OSError:
        logger.warning("Could not inspect %s.", directory, exc_info=True)
        return ()


class JobStorage:
    """Persist job blobs and reclaim artifacts under the SQLite write reservation."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or DEFAULT_ROOT
        self.jobs_dir = self.root / "jobs"
        self.db_path = self.root / "jobs.db"
        self._local = threading.local()
        atomic.mkdir_durable(self.jobs_dir)
        migrate_jobs_db(self._connect())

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

    def delete_if_status(self, job_id: str, status: JobStatus, *, remember: bool = False) -> bool:
        """Delete a job (row + on-disk artifacts) only if it still has ``status``.

        Used by the held-take sweeps and the session delete route to protect
        audio for a job that a concurrent submit moved to ``queued``.
        ``remember`` is as in :meth:`delete`. Directory removal follows a
        successful row delete.
        """
        return self._delete_row_first(job_id, " AND status = ?", (status,), remember)

    def delete_if_unchanged(self, row: ActiveJobRow) -> bool:
        """Delete the scanned job and its artifacts if its index row still matches."""
        return self._delete_row_first(
            row.id,
            " AND status = ? AND attempt = ? AND updated_at = ?",
            (row.status, row.attempt, row.updated_at),
        )

    def get(self, job_id: str) -> Job | None:
        # The index row is the source of truth for existence: a directory
        # without a row is crash residue from a row-first delete (invisible
        # here and reclaimed by sweep_orphan_job_dirs), and a create()'s blob
        # only becomes readable once its row commits.
        row = self._connect().execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone()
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

    def delete(self, job_id: str, *, remember: bool = False) -> bool:
        """Delete a job's index row (with ``remember``, keep its id in
        ``deleted_jobs``), then reclaim its directory.

        The row delete commits before any filesystem work, so a crash or a
        failed ``rmtree`` leaves at most a directory with no index row —
        invisible to every reader (listing and reads are row-driven) and
        reclaimed by :meth:`sweep_orphan_job_dirs`. A database failure leaves
        the job fully intact.
        """
        return self._delete_row_first(job_id, "", (), remember)

    def _delete_row_first(
        self, job_id: str, condition: str, params: tuple[str | int, ...], remember: bool = False
    ) -> bool:
        job_dir = self._job_dir(job_id)
        marked_here = False
        try:
            with self._transaction() as conn:
                deleted = conn.execute(
                    f"DELETE FROM jobs WHERE id = ?{condition}", (job_id, *params)
                ).rowcount
                if deleted:
                    mark_delete_intent(job_dir)
                    marked_here = True
                    if remember:
                        deleted_jobs.remember(conn, job_id)
                    receipt = self.deletion_receipt(job_id)
                    atomic_write_text(receipt, "deleted")
        except BaseException:
            if marked_here:
                clear_delete_intent(job_dir)
            raise
        if deleted == 0:
            # No row: nothing was deleted. Leave any existing delete-intent
            # marker untouched so another committed delete can finish cleanup.
            return False
        self._remove_job_dir(job_dir)
        if legacy_dir := legacy_session_dir(self.root, job_id):
            self._remove_job_dir(legacy_dir)
        self.settle_legacy_history()
        return True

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
          :func:`~vocal_analyzer.storage.job_trash.reclaim_legacy_tombstones`)
          — deferred entirely while the index has no rows, since its restore
          decisions need those rows.
        - ``deleted-jobs/<id>`` receipts once nothing is left that
          ``migrate --rebuild-index`` could re-index under that id: no
          ``jobs/<id>`` directory and no ``history.json`` row (after
          :meth:`settle_legacy_history`, which keeps them all if it fails).

        The scan runs inside one IMMEDIATE transaction so it cannot
        interleave with an in-flight write transaction; removals happen after
        it, each re-checking the row (:meth:`_remove_job_dir`) so a same-id
        recreation is handed its directory back.
        """
        legacy_queue = self.jobs_dir / LEGACY_TOMBSTONE_DIRNAME
        history_ids = self.settle_legacy_history()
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
                and TRASH_SUFFIX_RE.search(path.name)
                and conn.execute("SELECT 1 FROM jobs WHERE id = ?", (path.name,)).fetchone() is None
            ]
            orphans = [
                path
                for path in entries
                if path.is_dir()
                and not TRASH_SUFFIX_RE.search(path.name)
                and path.name != LEGACY_TOMBSTONE_DIRNAME
                and (path / DELETE_INTENT_FILENAME).exists()
                and conn.execute("SELECT 1 FROM jobs WHERE id = ?", (path.name,)).fetchone() is None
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
            remove_trash(path)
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
                reclaim_legacy_tombstones(legacy_queue, self._row_exists, self.jobs_dir)
        for path in orphans:
            self._remove_job_dir(path)
