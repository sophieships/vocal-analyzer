"""``jobs.db`` migrations keyed by ``PRAGMA user_version`` (ADR 0003 point 1)."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.helpers.jobs import finish
from vocal_analyzer.storage import migrations
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.migrations import UnsupportedDatabaseVersionError

PRE_ALTER_SCHEMA = Path(__file__).parents[1] / "fixtures" / "storage" / "jobs-db-12-columns.sql"
SNAPSHOT_DB = (
    Path.home() / "agents/vocal-analyzer/2026-10-23-architecture-design/data-snapshot/jobs.db"
)

COLUMNS_AFTER_MIGRATION_1 = [
    "id",
    "kind",
    "status",
    "phase",
    "message",
    "created_at",
    "updated_at",
    "label",
    "audio_path",
    "filename",
    "error_code",
    "schema_version",
    "attempt",
    "headline_f0",
    "headline_formant_dispersion",
    "headline_pitch_expressiveness",
    "duration_seconds",
    "analysis_method_version",
]

COLUMNS_AFTER_MIGRATION_2 = [*COLUMNS_AFTER_MIGRATION_1, "record_id"]
COLUMNS_AFTER_MIGRATION_4 = [*COLUMNS_AFTER_MIGRATION_2, "rerun_of"]
COLUMNS_AFTER_MIGRATION_5 = [*COLUMNS_AFTER_MIGRATION_4, "headline_resonance_scale"]
COLUMNS_AFTER_MIGRATION_8 = [*COLUMNS_AFTER_MIGRATION_5, "capture", "reading_vowels"]

LEGACY_AUDIO = "/data/vocal-analyzer/sessions/03c66fe1/audio.wav"


def _pre_alter_db(root: Path) -> Path:
    """A 12-column ``jobs.db`` at ``user_version`` 0 holding three rows."""
    root.mkdir(parents=True, exist_ok=True)
    db = root / "jobs.db"
    conn = sqlite3.connect(db)
    conn.executescript(PRE_ALTER_SCHEMA.read_text())
    conn.executemany(
        "INSERT INTO jobs (id, kind, status, phase, message, created_at, updated_at, label,"
        " audio_path, filename, error_code) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                "a",
                "analyze",
                "done",
                "done",
                "Migrated from saved session",
                "2026-04-21T05:08:54+00:00",
                "2026-04-21T05:08:54+00:00",
                "reading.wav",
                LEGACY_AUDIO,
                "reading.wav",
                None,
            ),
            (
                "b",
                "analyze",
                "done",
                "done",
                "Complete",
                "2026-06-10T06:57:51+00:00",
                "2026-06-10T06:59:56+00:00",
                None,
                "jobs/b/audio.wav",
                "take.wav",
                None,
            ),
            (
                "c",
                "analyze",
                "error",
                "error",
                "Analysis failed",
                "2026-06-11T00:00:00+00:00",
                "2026-06-11T00:00:01+00:00",
                None,
                None,
                None,
                "analysis_failed",
            ),
        ],
    )
    conn.commit()
    conn.close()
    return db


def _read(db: Path, sql: str) -> list[tuple]:
    conn = sqlite3.connect(db)
    try:
        return [tuple(row) for row in conn.execute(sql)]
    finally:
        conn.close()


def _version(db: Path) -> int:
    return _read(db, "PRAGMA user_version")[0][0]


def _columns(db: Path) -> list[str]:
    return [row[1] for row in _read(db, "PRAGMA table_info(jobs)")]


def _dump(db: Path) -> bytes:
    conn = sqlite3.connect(db)
    try:
        return "\n".join(conn.iterdump()).encode()
    finally:
        conn.close()


def _rows_dump(db: Path) -> bytes:
    columns = ", ".join(COLUMNS_AFTER_MIGRATION_1)
    rows = _read(db, f"SELECT {columns} FROM jobs ORDER BY id")
    return "\n".join(repr(row) for row in rows).encode()


def test_a_new_store_is_created_at_version_8_with_23_columns(tmp_path: Path) -> None:
    JobStore(tmp_path)

    assert _version(tmp_path / "jobs.db") == 8
    assert _columns(tmp_path / "jobs.db") == COLUMNS_AFTER_MIGRATION_8


def test_the_migrations_complete_the_12_column_table_and_keep_every_value(
    tmp_path: Path,
) -> None:
    db = _pre_alter_db(tmp_path)
    assert _version(db) == 0

    JobStore(tmp_path)

    assert _version(db) == 8
    assert _columns(db) == COLUMNS_AFTER_MIGRATION_8
    assert _read(db, "SELECT * FROM deleted_jobs") == []
    assert _read(db, "SELECT * FROM jobs ORDER BY id") == [
        (
            "a",
            "analyze",
            "done",
            "done",
            "Migrated from saved session",
            "2026-04-21T05:08:54+00:00",
            "2026-04-21T05:08:54+00:00",
            "reading.wav",
            LEGACY_AUDIO,
            "reading.wav",
            None,
            "2",
            0,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "b",
            "analyze",
            "done",
            "done",
            "Complete",
            "2026-06-10T06:57:51+00:00",
            "2026-06-10T06:59:56+00:00",
            None,
            "jobs/b/audio.wav",
            "take.wav",
            None,
            "2",
            0,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "c",
            "analyze",
            "error",
            "error",
            "Analysis failed",
            "2026-06-11T00:00:00+00:00",
            "2026-06-11T00:00:01+00:00",
            None,
            None,
            None,
            "analysis_failed",
            "2",
            0,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
        ),
    ]


def test_a_row_from_before_the_headline_columns_lists_its_headlines_from_the_blob(
    tmp_path: Path,
) -> None:
    """After migration 1 the added columns are NULL; the listing reads the blob instead."""
    result = {
        "analysis": {"pitch": {"median": 187.5}},
        "metrics": [
            {"key": "f0", "value": 187.5},
            {"key": "formant_dispersion", "value": 1180.0},
            {"key": "pitch_expressiveness", "value": 4.25},
            {"key": "duration_seconds", "value": 12.5},
        ],
    }
    store = JobStore(tmp_path)
    store.create(Job.new(id="session-1", input={}, label="voice.wav"))
    finish(store, "session-1", result=result)
    # Rebuild the table as it was before the ALTERs, at version 0.
    conn = store._connect()
    conn.executescript(
        """
        CREATE TABLE jobs_legacy AS
            SELECT id, kind, status, phase, message, created_at, updated_at,
                   label, audio_path, filename, error_code, schema_version
            FROM jobs;
        DROP TABLE jobs;
        ALTER TABLE jobs_legacy RENAME TO jobs;
        PRAGMA user_version = 0;
        """
    )
    conn.commit()

    reopened = JobStore(tmp_path)

    assert _columns(tmp_path / "jobs.db") == COLUMNS_AFTER_MIGRATION_8
    job = reopened.get("session-1")
    assert job is not None
    assert job.result == result
    sessions, _ = reopened.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10
    )
    assert sessions[0].headlines == {
        "f0": 187.5,
        "formant_dispersion": 1180.0,
        "pitch_expressiveness": 4.25,
    }
    assert sessions[0].duration_seconds == 12.5


def test_opening_a_migrated_store_again_changes_nothing(tmp_path: Path) -> None:
    db = _pre_alter_db(tmp_path)
    JobStore(tmp_path)
    after_first_open = _dump(db)

    JobStore(tmp_path)

    assert _version(db) == 8
    assert _dump(db) == after_first_open


def test_migration_2_fills_the_record_id_of_each_analysis_from_its_blob(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="practice-take", input={"record_id": "7ec0bd00"}))
    store.create(Job.new(id="upload", input={}))
    # Bring the table back to version 1, before the columns of migrations 2, 4, 5, 6 and 8 existed.
    conn = store._connect()
    conn.execute("DROP INDEX idx_jobs_record_id")
    conn.execute("ALTER TABLE jobs DROP COLUMN record_id")
    conn.execute("DROP INDEX idx_jobs_rerun_of")
    conn.execute("ALTER TABLE jobs DROP COLUMN rerun_of")
    conn.execute("ALTER TABLE jobs DROP COLUMN reading_vowels")
    conn.execute("ALTER TABLE jobs DROP COLUMN capture")
    conn.execute("ALTER TABLE jobs DROP COLUMN headline_resonance_scale")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()

    JobStore(tmp_path)

    assert _read(tmp_path / "jobs.db", "SELECT id, record_id FROM jobs ORDER BY id") == [
        ("practice-take", "7ec0bd00"),
        ("upload", None),
    ]


def test_migration_4_fills_the_rerun_of_each_rerun_from_its_blob(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="rerun", input={"rerun_of": "take"}))
    store.create(Job.new(id="take", input={}))
    # Bring the table back to version 3, before migrations 4, 5, 6 and 8 existed.
    conn = store._connect()
    conn.execute("DROP INDEX idx_jobs_rerun_of")
    conn.execute("ALTER TABLE jobs DROP COLUMN rerun_of")
    conn.execute("ALTER TABLE jobs DROP COLUMN reading_vowels")
    conn.execute("ALTER TABLE jobs DROP COLUMN capture")
    conn.execute("ALTER TABLE jobs DROP COLUMN headline_resonance_scale")
    conn.execute("PRAGMA user_version = 3")
    conn.commit()

    JobStore(tmp_path)

    assert _read(tmp_path / "jobs.db", "SELECT id, rerun_of FROM jobs ORDER BY id") == [
        ("rerun", "take"),
        ("take", None),
    ]


def test_migrations_backfill_scale_and_capture_from_result_blobs(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="from-analysis", input={}, label="legacy.wav"))
    finish(
        store,
        "from-analysis",
        result={
            "analysis": {
                "resonance_scale": {"scale": 1.075, "voiced_s": 8},
                "audio_info": {"sample_rate": 16000},
            },
            "metrics": [],
        },
    )
    store.create(Job.new(id="from-metrics", input={}, label="new.wav"))
    finish(
        store,
        "from-metrics",
        result={"analysis": {}, "metrics": [{"key": "resonance_scale", "value": 0.94}]},
    )
    store.create(Job.new(id="withheld", input={}, label="vowel.wav"))
    finish(store, "withheld", result={"analysis": {}, "metrics": []})
    conn = store._connect()
    conn.execute("ALTER TABLE jobs DROP COLUMN reading_vowels")
    conn.execute("ALTER TABLE jobs DROP COLUMN capture")
    conn.execute("ALTER TABLE jobs DROP COLUMN headline_resonance_scale")
    conn.execute("PRAGMA user_version = 4")
    conn.commit()

    sessions, _ = JobStore(tmp_path).list_session_headlines()
    assert next(row.capture for row in sessions if row.id == "from-analysis") == {
        "audio_info": {"sample_rate": 16000},
        "resonance_scale_voiced_s": 8,
    }
    assert _read(
        tmp_path / "jobs.db", "SELECT id, headline_resonance_scale FROM jobs ORDER BY id"
    ) == [
        ("from-analysis", 1.075),
        ("from-metrics", 0.94),
        ("withheld", None),
    ]


def test_a_failing_migration_leaves_the_database_at_its_old_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _pre_alter_db(tmp_path)
    before = _dump(db)

    def _fails(conn: sqlite3.Connection) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(migrations, "MIGRATIONS", (migrations.MIGRATIONS[0], _fails))

    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        JobStore(tmp_path)

    assert _version(db) == 0
    assert _dump(db) == before


def test_a_database_from_a_newer_build_is_refused_untouched(tmp_path: Path) -> None:
    db = _pre_alter_db(tmp_path)
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA user_version = 9")
    conn.close()
    before = _dump(db)

    with pytest.raises(UnsupportedDatabaseVersionError) as raised:
        JobStore(tmp_path)

    assert (raised.value.found, raised.value.supported) == (9, 8)
    assert "schema version 9" in str(raised.value)
    assert _version(db) == 9
    assert _dump(db) == before


@pytest.mark.skipif(
    not SNAPSHOT_DB.exists(),
    reason="the owner's data snapshot exists only on her machine (ADR 0003 prediction)",
)
def test_the_snapshot_database_migrates_with_byte_identical_rows(tmp_path: Path) -> None:
    """ADR 0003's falsifiable prediction, on a copy of the snapshot's ``jobs.db``.

    43 rows, 18 columns, ``user_version`` 0 before; 11 rows keep an ``audio_path``
    under the legacy ``sessions/<id>/`` layout, which a migration must not rewrite.
    """
    for suffix in ("", "-wal", "-shm"):
        source = SNAPSHOT_DB.with_name(SNAPSHOT_DB.name + suffix)
        if source.exists():
            shutil.copy2(source, tmp_path / source.name)
    db = tmp_path / "jobs.db"
    assert _version(db) == 0
    before = _rows_dump(db)

    JobStore(tmp_path)

    assert _version(db) == 8
    assert _rows_dump(db) == before
    assert _read(db, "SELECT count(*) FROM jobs") == [(43,)]
    assert _read(db, "SELECT count(*) FROM jobs WHERE audio_path LIKE '%/sessions/%'") == [(11,)]
    after_first_open = _dump(db)
    JobStore(tmp_path)
    assert _dump(db) == after_first_open


def test_version_seven_refreshes_existing_progress_details(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="speech", input={}, label="speech.wav"))
    finish(
        store,
        "speech",
        result={
            "analysis": {
                "pitch": {"iqr_hz": 0},
                "sibilants": {"center_of_gravity_hz": 6050, "total_duration_s": 0.5},
            },
            "metrics": [{"key": "f0", "value": 200}],
        },
    )
    conn = store._connect()
    conn.execute("UPDATE jobs SET capture = '{}'")
    conn.execute("PRAGMA user_version = 6")
    conn.commit()
    sessions, _ = JobStore(tmp_path).list_session_headlines()
    assert sessions[0].capture == {
        "pitch_iqr_hz": 0,
        "sibilant_cog_hz": 6050,
        "sibilant_duration_s": 0.5,
    }


def test_version_eight_adds_reading_storage_to_version_seven(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    conn = store._connect()
    conn.execute("ALTER TABLE jobs DROP COLUMN reading_vowels")
    conn.execute("PRAGMA user_version = 7")
    conn.commit()
    JobStore(tmp_path)
    assert _version(tmp_path / "jobs.db") == 8
    assert _columns(tmp_path / "jobs.db") == COLUMNS_AFTER_MIGRATION_8
