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
``sessions/<id>/`` layout keep their ``audio_path``. The index stays
rebuildable from the job blobs (``migrate --rebuild-index``). Migrations are
history: once released, a migration's statements do not change, so they name
their columns literally instead of importing the store's current column lists.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable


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


MIGRATIONS: tuple[Callable[[sqlite3.Connection], None], ...] = (_migration_1,)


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
