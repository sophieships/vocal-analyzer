"""Numbered SQLite schema migrations keyed by ``PRAGMA user_version`` (ADR 0003).

``apply_migrations`` runs a database's list; ``jobs.db``'s list is here and
``practice.db``'s is in ``storage/practice_db.py``. The rest of this docstring
describes ``jobs.db``.

``user_version`` counts the migrations a database has received: 0 is a
database from before versioning (anything from the 12-column table of
2026-05 to the 18-column table its in-place ALTERs produced), and migration
``n`` moves it to ``n``. Every open runs the missing migrations in order inside
one ``BEGIN IMMEDIATE`` transaction, so two processes opening the same old
database cannot both apply a migration, and a crash part-way leaves the
previous version. A database stamped with a version this build does not know
was written by a newer build; opening it raises
:class:`UnsupportedDatabaseVersionError` instead of reading rows whose
meaning may have changed.

A migration never rewrites stored values: rows written under the legacy
``sessions/<id>/`` layout keep their ``audio_path``. A migration that adds a
column fills it from the job blobs beside the database, as a rebuild would. The index stays
rebuildable from the job blobs (``migrate --rebuild-index``). Migrations are
history: once released, a migration's statements do not change, so they name
their columns literally instead of importing the store's current column lists.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path

from vocal_analyzer.storage.job_headlines import capture_summary

logger = logging.getLogger(__name__)


class UnsupportedDatabaseVersionError(RuntimeError):
    """A database carries a ``user_version`` newer than this build's migrations."""

    def __init__(self, database: str, found: int, supported: int) -> None:
        super().__init__(
            f"{database} is at schema version {found}, but this version of Vocal Analyzer "
            f"reads up to {supported}; it was written by a newer version. Update Vocal "
            "Analyzer to open it."
        )
        self.found = found
        self.supported = supported


def _migration_1(conn: sqlite3.Connection) -> None:
    """Create the 12-column table or complete an older one to the 18 columns.

    A database at version 0 may hold any of the shapes the pre-versioning
    ALTERs produced, so each column is added only when missing; on a
    database that already has all 18 the migration changes nothing but the
    version.
    """
    conn.execute(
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
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_jobs_kind_status_created
            ON jobs (kind, status, created_at DESC, id DESC)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_jobs_kind_status_label_created
            ON jobs (kind, status, created_at DESC, id DESC)
            WHERE label IS NOT NULL
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_schema_version ON jobs (schema_version)")
    existing = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    for column, declaration in (
        ("attempt", "INTEGER NOT NULL DEFAULT 0"),
        ("headline_f0", "REAL"),
        ("headline_formant_dispersion", "REAL"),
        ("headline_pitch_expressiveness", "REAL"),
        ("duration_seconds", "REAL"),
        ("analysis_method_version", "TEXT"),
    ):
        if column not in existing:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} {declaration}")


def _migration_2(conn: sqlite3.Connection) -> None:
    """Index each analysis by the practice record it was made for.

    The column is filled from ``input.record_id`` in ``jobs/<id>/job.json``; a
    blob that cannot be read leaves its row NULL until ``migrate --rebuild-index``.
    """
    conn.execute("ALTER TABLE jobs ADD COLUMN record_id TEXT")
    conn.execute(
        "CREATE INDEX idx_jobs_record_id ON jobs (record_id, created_at) "
        "WHERE record_id IS NOT NULL"
    )
    database = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    for (job_id,) in conn.execute("SELECT id FROM jobs").fetchall():
        blob = database.parent / "jobs" / job_id / "job.json"
        try:
            record_id = (
                json.loads(blob.read_text(encoding="utf-8")).get("input", {}).get("record_id")
            )
        except (OSError, ValueError, AttributeError) as exc:
            logger.warning("jobs.db: record_id of %s left empty (%s).", job_id, exc)
            continue
        if isinstance(record_id, str):
            conn.execute("UPDATE jobs SET record_id = ? WHERE id = ?", (record_id, job_id))


def _migration_3(conn: sqlite3.Connection) -> None:
    """Keep the ids of the recordings the person deleted (``storage/deleted_jobs.py``).

    The table starts empty: a delete from before it left no record to fill it from.
    """
    conn.execute(
        "CREATE TABLE IF NOT EXISTS deleted_jobs (id TEXT PRIMARY KEY, deleted_at TEXT NOT NULL)"
    )


def _migration_4(conn: sqlite3.Connection) -> None:
    """Index each re-run by the session it re-analyzed.

    The column is filled from ``input.rerun_of`` in ``jobs/<id>/job.json``; a blob
    that cannot be read leaves its row NULL until ``migrate --rebuild-index``.
    """
    conn.execute("ALTER TABLE jobs ADD COLUMN rerun_of TEXT")
    conn.execute("CREATE INDEX idx_jobs_rerun_of ON jobs (rerun_of) WHERE rerun_of IS NOT NULL")
    database = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    for (job_id,) in conn.execute("SELECT id FROM jobs").fetchall():
        blob = database.parent / "jobs" / job_id / "job.json"
        try:
            rerun_of = json.loads(blob.read_text(encoding="utf-8")).get("input", {}).get("rerun_of")
        except (OSError, ValueError, AttributeError) as exc:
            logger.warning("jobs.db: rerun_of of %s left empty (%s).", job_id, exc)
            continue
        if isinstance(rerun_of, str):
            conn.execute("UPDATE jobs SET rerun_of = ? WHERE id = ?", (rerun_of, job_id))


def _migration_5(conn: sqlite3.Connection) -> None:
    """Cache saved ``resonance_scale`` alongside the other session headline columns.

    Backfills from each job's ``result.json`` (checking ``metrics`` and falling back to
    ``analysis.resonance_scale.scale`` for recordings analyzed before the display metric
    existed). Unreadable blobs stay NULL until ``migrate --rebuild-index``.
    """
    conn.execute("ALTER TABLE jobs ADD COLUMN headline_resonance_scale REAL")
    database = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    for (job_id,) in conn.execute("SELECT id FROM jobs WHERE status = 'done'").fetchall():
        blob = database.parent / "jobs" / job_id / "result.json"
        if not blob.exists():
            continue
        try:
            payload = json.loads(blob.read_text(encoding="utf-8"))
        except (OSError, ValueError, AttributeError) as exc:
            logger.warning("jobs.db: headline_resonance_scale of %s left empty (%s).", job_id, exc)
            continue
        if not isinstance(payload, dict):
            continue
        scale: float | None = None
        raw_metrics = payload.get("metrics")
        if isinstance(raw_metrics, list):
            for entry in raw_metrics:
                if (
                    isinstance(entry, dict)
                    and entry.get("key") == "resonance_scale"
                    and isinstance(entry.get("value"), (int, float))
                ):
                    scale = float(entry["value"])
                    break
        if scale is None:
            analysis = payload.get("analysis")
            raw_rs = analysis.get("resonance_scale") if isinstance(analysis, dict) else None
            if isinstance(raw_rs, dict) and isinstance(raw_rs.get("scale"), (int, float)):
                scale = float(raw_rs["scale"])
        if scale is not None:
            conn.execute(
                "UPDATE jobs SET headline_resonance_scale = ? WHERE id = ?", (scale, job_id)
            )


def _migration_6(conn: sqlite3.Connection) -> None:
    """Backfill capture conditions without reanalyzing audio or changing saved reports."""
    conn.execute("ALTER TABLE jobs ADD COLUMN capture TEXT")
    _backfill_capture(conn)


def _backfill_capture(conn: sqlite3.Connection) -> None:
    """Refresh the derived list fields from saved reports, including pitch and sibilants."""
    database = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    for (job_id,) in conn.execute("SELECT id FROM jobs WHERE status = 'done'").fetchall():
        blob = database.parent / "jobs" / job_id / "result.json"
        if not blob.exists():
            continue
        try:
            payload = json.loads(blob.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("jobs.db: capture of %s left empty (%s).", job_id, exc)
            continue
        if isinstance(payload, dict) and (capture := capture_summary(payload)):
            conn.execute("UPDATE jobs SET capture = ? WHERE id = ?", (json.dumps(capture), job_id))


def _migration_8(conn: sqlite3.Connection) -> None:
    """Older reports have no verified reading vowels to index."""
    if not any(row[1] == "reading_vowels" for row in conn.execute("PRAGMA table_info(jobs)")):
        conn.execute("ALTER TABLE jobs ADD COLUMN reading_vowels TEXT")


MIGRATIONS: tuple[Callable[[sqlite3.Connection], None], ...] = (
    _migration_1,
    _migration_2,
    _migration_3,
    _migration_4,
    _migration_5,
    _migration_6,
    _backfill_capture,  # Version 7 adds pitch spread and sibilants to existing summaries.
    _migration_8,
)


Migration = Callable[[sqlite3.Connection], None]


def _version(conn: sqlite3.Connection, migrations: tuple[Migration, ...], database: str) -> int:
    version: int = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > len(migrations):
        raise UnsupportedDatabaseVersionError(database, version, len(migrations))
    return version


def apply_migrations(
    conn: sqlite3.Connection, migrations: tuple[Migration, ...], database: str
) -> None:
    """Bring ``conn``'s database to ``len(migrations)``; a current database is left unchanged.

    ``database`` names the file in the error for a newer version. The first read
    takes no lock, so opening a current database never waits for a writer; the
    version is read again under the writer reservation because another process
    may have migrated in between.
    """
    if _version(conn, migrations, database) == len(migrations):
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        for number in range(_version(conn, migrations, database) + 1, len(migrations) + 1):
            migrations[number - 1](conn)
            conn.execute(f"PRAGMA user_version = {number}")
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


def migrate_jobs_db(conn: sqlite3.Connection) -> None:
    """Bring ``jobs.db`` to its latest version."""
    apply_migrations(conn, MIGRATIONS, "jobs.db")
