"""The recordings the person deleted, so a backup restore does not bring them back.

``jobs.db``'s ``deleted_jobs`` table (migration 3) holds one row per id. ``JobStore.delete``
writes it in the transaction that deletes the job's row when the person deleted the
recording or a re-analysis replaced it, as the browser's session tombstones do
(``web/app/storage/session-delete.ts``). Undoing a restore, a failed save's cleanup and the
retention sweeps write nothing, so the backup a recording came from can bring it back.
Deletes from before migration 3 are not recorded (Sophie, 1 Nov 2026).
"""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path


def remember(conn: sqlite3.Connection, job_id: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO deleted_jobs (id, deleted_at) VALUES (?, ?)",
        (job_id, datetime.now(UTC).isoformat()),
    )


def read_rows(database: Path) -> list[tuple[str, str]]:
    """Every ``(id, deleted_at)`` in ``database``, a ``jobs.db`` at migration 3 or later."""
    conn = sqlite3.connect(database)
    try:
        return conn.execute("SELECT id, deleted_at FROM deleted_jobs").fetchall()
    finally:
        conn.close()


def read_moved_rows(files: list[tuple[Path, Path]]) -> list[tuple[str, str]]:
    """:func:`read_rows` of a ``jobs.db`` whose files were moved; ``files`` pairs each one's
    original path with where it is now. They are read as copies under their original
    names: SQLite finds the -wal file by name, and opening a database rewrites its -shm
    file, which must stay as it was for the files to be put back."""
    with tempfile.TemporaryDirectory() as scratch:
        for original, moved in files:
            shutil.copy2(moved, Path(scratch) / original.name)
        return read_rows(Path(scratch) / "jobs.db")


def write_rows(database: Path, rows: list[tuple[str, str]]) -> None:
    """Add ``rows`` from :func:`read_rows` to ``database``, a ``jobs.db`` at migration 3
    or later."""
    conn = sqlite3.connect(database)
    try:
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO deleted_jobs (id, deleted_at) VALUES (?, ?)", rows
            )
    finally:
        conn.close()
