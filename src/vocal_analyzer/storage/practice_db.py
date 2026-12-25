"""``practice.db``: the installed app's practice records and their tombstones (ADR 0003).

A record is one row keyed by its ``record_id``: the JSON entry the app wrote and
the timestamp the list orders by. A tombstone is the id of a deleted record; a
create for it is refused. ``PRAGMA user_version`` numbers the schema, as in
``jobs.db``. The records are not in ``jobs.db`` because that index is rebuilt
from the job blobs (``migrate --rebuild-index``) and practice records exist
nowhere else.

Before this store, the records lived in ``practice_records.json`` and the
deleted ids in ``practice_deleted_ids.json`` beside it. The first open in each
process imports both: every deleted id becomes a tombstone, and a record whose
id is neither stored nor deleted is inserted. The app never writes either file
again, so an older version still reads the history up to the switch. A record
stores no analysis id: its analysis is the one whose ``record_id`` is the
record's id. An imported record whose ``session_id`` names an analysis without a
``record_id`` gives that analysis its id, so the link survives an index rebuild.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Any

from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.migrations import apply_migrations

logger = logging.getLogger(__name__)

PRACTICE_DB_FILENAME = "practice.db"
LEGACY_RECORDS_FILENAME = "practice_records.json"
LEGACY_DELETED_IDS_FILENAME = "practice_deleted_ids.json"

_imported: set[Path] = set()
_import_lock = Lock()


class PracticeHistoryUnreadableError(RuntimeError):
    """A former practice file cannot be read, so its history cannot be imported."""

    def __init__(self, filename: str) -> None:
        super().__init__(
            f"Practice history ({filename} in the data folder) could not be read, so it "
            "was not imported. Restore the file and reload the page; the import then runs again."
        )


def _migration_1(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE records (record_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, "
        "entry TEXT NOT NULL)"
    )
    conn.execute("CREATE TABLE tombstones (record_id TEXT PRIMARY KEY)")


MIGRATIONS = (_migration_1,)


def _legacy_list(path: Path, filename: str) -> list[Any]:
    """The JSON list in the former practice file ``filename``; a missing file is empty."""
    source = path.with_name(filename)
    if not source.exists():
        return []
    try:
        value = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PracticeHistoryUnreadableError(filename) from exc
    if not isinstance(value, list):
        raise PracticeHistoryUnreadableError(filename)
    return value


def _import_legacy(conn: sqlite3.Connection, path: Path) -> None:
    with _import_lock:
        if path in _imported:
            return
        deleted = _legacy_list(path, LEGACY_DELETED_IDS_FILENAME)
        if not all(isinstance(record_id, str) for record_id in deleted):
            raise PracticeHistoryUnreadableError(LEGACY_DELETED_IDS_FILENAME)
        records = _legacy_list(path, LEGACY_RECORDS_FILENAME)
        links: list[tuple[str, str]] = []
        with _transaction(conn):
            conn.executemany("INSERT OR IGNORE INTO tombstones VALUES (?)", [(i,) for i in deleted])
            for entry in records:
                if not (isinstance(entry, dict) and "id" in entry and "timestamp" in entry):
                    logger.warning("Not importing a malformed practice record: %.200r", entry)
                    continue
                record_id = str(entry["id"])
                conn.execute(
                    "INSERT OR IGNORE INTO records SELECT ?, ?, ? WHERE NOT EXISTS "
                    "(SELECT 1 FROM tombstones WHERE record_id = ?)",
                    (record_id, str(entry["timestamp"]), json.dumps(entry), record_id),
                )
                if isinstance(entry.get("session_id"), str):
                    links.append((entry["session_id"], record_id))
        if links:
            jobs = JobStore(path.parent)
            for job_id, record_id in links:
                jobs.link_record(job_id, record_id)
        _imported.add(path)


@contextmanager
def _transaction(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


@contextmanager
def practice_db(path: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    """A connection to the store at ``path``, migrated, with the former files imported.

    With ``write`` the body runs in one ``BEGIN IMMEDIATE`` transaction, so a
    check and the write that depends on it cannot interleave with another writer.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5.0, isolation_level=None)
    try:
        # Some SQLite builds leave a deleted record's entry in free pages.
        conn.execute("PRAGMA secure_delete = ON")
        apply_migrations(conn, MIGRATIONS, PRACTICE_DB_FILENAME)
        _import_legacy(conn, path)
        if write:
            with _transaction(conn):
                yield conn
        else:
            yield conn
    finally:
        conn.close()


def entries(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every stored entry, newest first."""
    rows = conn.execute("SELECT entry FROM records ORDER BY timestamp DESC, record_id")
    return [json.loads(entry) for (entry,) in rows]


def entry(conn: sqlite3.Connection, record_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT entry FROM records WHERE record_id = ?", (record_id,)).fetchone()
    return None if row is None else dict(json.loads(row[0]))


def put(conn: sqlite3.Connection, record_id: str, timestamp: str, value: dict[str, Any]) -> None:
    """Store ``value`` as the entry of ``record_id``, replacing one stored before."""
    conn.execute(
        "INSERT OR REPLACE INTO records VALUES (?, ?, ?)",
        (record_id, timestamp, json.dumps(value)),
    )


def is_deleted(conn: sqlite3.Connection, record_id: str) -> bool:
    query = "SELECT 1 FROM tombstones WHERE record_id = ?"
    return conn.execute(query, (record_id,)).fetchone() is not None


def deleted_ids(conn: sqlite3.Connection) -> list[str]:
    return [record_id for (record_id,) in conn.execute("SELECT record_id FROM tombstones")]


def delete(conn: sqlite3.Connection, record_id: str) -> bool:
    """Remove the record and write its tombstone; an unknown id changes nothing."""
    if not conn.execute("DELETE FROM records WHERE record_id = ?", (record_id,)).rowcount:
        return False
    conn.execute("INSERT OR IGNORE INTO tombstones VALUES (?)", (record_id,))
    return True


def remove(conn: sqlite3.Connection, record_id: str) -> bool:
    """Remove the record without a tombstone, for undoing the restore that added it."""
    return bool(conn.execute("DELETE FROM records WHERE record_id = ?", (record_id,)).rowcount)
