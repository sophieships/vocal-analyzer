"""Reclaim orphaned job artifacts and obsolete deletion receipts."""

from __future__ import annotations

import contextlib
import logging
import sqlite3
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

from vocal_analyzer.storage.delete_intent import DELETE_INTENT_FILENAME
from vocal_analyzer.storage.job_trash import (
    LEGACY_TOMBSTONE_DIRNAME,
    TRASH_SUFFIX_RE,
    reclaim_legacy_tombstones,
    remove_trash,
)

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


def reclaim_orphan_job_dirs(
    root: Path,
    jobs_dir: Path,
    history_ids: set[str] | None,
    *,
    transaction: Callable[[], AbstractContextManager[sqlite3.Connection]],
    row_exists: Callable[[str], bool],
    remove_orphan: Callable[[Path], None],
) -> None:
    """Reclaim job artifacts that positively cannot belong to a live job.

    Four kinds of entry are reclaimed, each on its own evidence:

    - ``<id>.deleting-<nonce>`` trash under ``jobs/`` or ``sessions/``
      (the exact suffix shape, and only when no row exists under the full
      name): a delete moved it aside and crashed before finishing its
      ``rmtree``.
    - a rowless directory carrying the ``.delete-intent`` marker that
      job deletes touch before their row commit: the crash window between
      commit and rename. The marker is the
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
      settling legacy history, which keeps them all if it fails).

    The scan runs inside one IMMEDIATE transaction so it cannot
    interleave with an in-flight write transaction; removals happen after
    it, each re-checking the row (via ``remove_orphan``) so a same-id
    recreation is handed its directory back.
    """
    legacy_queue = jobs_dir / LEGACY_TOMBSTONE_DIRNAME
    with transaction() as conn:
        try:
            entries = tuple(jobs_dir.iterdir())
        except OSError:
            logger.warning("Could not inspect the jobs directory.", exc_info=True)
            return
        trash = [
            path
            for path in (*entries, *_dir_entries(root / "sessions"))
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
            for receipt in _dir_entries(root / "deleted-jobs"):
                if receipt.name in history_ids or (jobs_dir / receipt.name).exists():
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
            # Older installs created this directory unconditionally. Removing
            # an empty queue needs no restore decisions.
            with contextlib.suppress(OSError):
                legacy_queue.rmdir()
        elif index_rows == 0:
            logger.error(
                "Deferring legacy deletion-queue reclaim: the index has "
                "no rows to base restore decisions on. If jobs.db was "
                "lost, run 'vocal-analyzer migrate --rebuild-index'."
            )
        else:
            reclaim_legacy_tombstones(legacy_queue, row_exists, jobs_dir)
    for path in orphans:
        remove_orphan(path)
