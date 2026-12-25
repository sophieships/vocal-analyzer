"""Failed index rebuilds preserve or restore persisted jobs and database files."""

from __future__ import annotations

import gc
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from vocal_analyzer.cli import migrate_cmd
from vocal_analyzer.cli.migrate_cmd import migrate_storage
from vocal_analyzer.models.session import SCHEMA_VERSION as SESSION_SCHEMA_VERSION
from vocal_analyzer.storage import deleted_jobs
from vocal_analyzer.storage.atomic import try_lock_root
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore


def test_rebuild_index_restores_db_when_store_init_fails(
    tmp_path: Path,
    monkeypatch,
) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text("[]")
    db_path = tmp_path / "jobs.db"
    db_path.write_bytes(b"old-db")

    def _fail_store(_root):
        raise OSError("cannot open db")

    monkeypatch.setattr(migrate_cmd, "JobStore", _fail_store)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert summary.errors
    assert db_path.read_bytes() == b"old-db"
    assert not (tmp_path / "jobs.db.bak").exists()


def test_failed_rebuild_reports_backups_it_could_not_put_back(
    tmp_path: Path,
    monkeypatch,
) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text("[]")
    (tmp_path / "jobs.db").write_bytes(b"old-db")

    def _fail_store(_root):
        raise OSError("cannot open db")

    real_replace = Path.replace

    def flaky_replace(self: Path, target: Path) -> Path:
        if self.name == "jobs.db.bak":
            raise OSError("permission denied")
        return real_replace(self, target)

    monkeypatch.setattr(migrate_cmd, "JobStore", _fail_store)
    monkeypatch.setattr(Path, "replace", flaky_replace)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert (tmp_path / "jobs.db.bak").read_bytes() == b"old-db"
    restore_errors = [e for e in summary.errors if "could not be put back" in e]
    assert len(restore_errors) == 1
    assert "jobs.db.bak: permission denied" in restore_errors[0]
    assert not any("restored original database files" in e for e in summary.errors)


def test_failed_rebuild_restores_all_db_files_and_reports_restoration(
    tmp_path: Path,
    monkeypatch,
) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text("[]")
    original_bytes = {
        "jobs.db": b"main-database-bytes",
        "jobs.db-wal": b"write-ahead-log-bytes",
        "jobs.db-shm": b"shared-memory-bytes",
    }
    for name, data in original_bytes.items():
        (tmp_path / name).write_bytes(data)

    def _fail_store(_root):
        # Raise after migrate has backed up and unlinked the originals.
        raise OSError("cannot open db")

    monkeypatch.setattr(migrate_cmd, "JobStore", _fail_store)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    # Every original database file is restored byte-for-byte with no stray backups.
    for name, data in original_bytes.items():
        assert (tmp_path / name).read_bytes() == data
        assert not (tmp_path / f"{name}.bak").exists()

    # The failure is surfaced...
    assert any("cannot open db" in error for error in summary.errors)
    # ...and so is the fact that the originals were restored, naming each file
    # (the main jobs.db and both sidecars) exactly.
    restoration_messages = [error for error in summary.errors if "restored" in error]
    assert len(restoration_messages) == 1
    message = restoration_messages[0]
    named = set(message[message.index("(") + 1 : message.rindex(")")].split(", "))
    assert named == set(original_bytes)


def test_failed_rebuild_without_backup_reports_failure_without_claiming_restore(
    tmp_path: Path,
    monkeypatch,
) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text("[]")
    # No pre-existing jobs.db files, so there is nothing to back up or restore.

    def _fail_store(_root):
        raise OSError("cannot open db")

    monkeypatch.setattr(migrate_cmd, "JobStore", _fail_store)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    # The failure is still reported even though nothing was backed up...
    assert any("cannot open db" in error for error in summary.errors)
    # ...but the summary must not claim it restored files that never existed.
    assert not any("restored" in error for error in summary.errors)


def test_indexing_failure_with_backups_rolls_back_and_reports_zero_indexed(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # A store that already has one job — the database the rollback must preserve.
    original_store = JobStore(tmp_path)
    original_store.create(
        Job.new(id="pre-existing", filename="voice.wav", label="voice.wav").with_updates(
            status="done", phase="done", result={"analysis": {"pitch": {}}}
        )
    )
    history_path = tmp_path / "history.json"
    history_path.write_text(
        json.dumps(
            [
                {
                    "schema_version": SESSION_SCHEMA_VERSION,
                    "id": f"session-{n}",
                    "timestamp": f"2026-01-0{n}T00:00:00+00:00",
                    "file_path": f"/tmp/voice-{n}.wav",
                    "label": f"voice-{n}",
                }
                for n in (1, 2)
            ]
        )
    )

    class _FailingCreateStore(JobStore):
        def create(self, job: Job) -> Job:
            if job.id == "session-2":
                # Simulate a partial blob write before the failure hits.
                (self.jobs_dir / job.id).mkdir(parents=True, exist_ok=True)
                raise OSError("disk full while writing session-2")
            return super().create(job)

    monkeypatch.setattr(migrate_cmd, "JobStore", _FailingCreateStore)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    # Both the row failure and the rollback are surfaced.
    assert any("session-2" in error for error in summary.errors)
    assert any("discarded" in error for error in summary.errors)
    # The count matches what actually persisted: the rebuilt store was
    # discarded, so this run indexed nothing.
    assert summary.jobs_indexed == 0
    # The restored index contains exactly the original job.
    restored = JobStore(tmp_path)
    jobs, _cursor = restored.list()
    assert [job.id for job in jobs] == ["pre-existing"]
    # No blobs are orphaned relative to the restored index: the blob written
    # for session-1 and the partial one for session-2 are both gone, while
    # the pre-existing blob survives.
    assert not (tmp_path / "jobs" / "session-1").exists()
    assert not (tmp_path / "jobs" / "session-2").exists()
    assert (tmp_path / "jobs" / "pre-existing" / "job.json").exists()
    # The backups were consumed by the restore.
    assert not list(tmp_path.glob("jobs.db*.bak"))


def test_indexing_failure_without_prior_db_keeps_partial_store_and_count(
    tmp_path: Path,
    monkeypatch,
) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text(
        json.dumps(
            [
                {
                    "schema_version": SESSION_SCHEMA_VERSION,
                    "id": f"session-{n}",
                    "timestamp": f"2026-01-0{n}T00:00:00+00:00",
                    "file_path": f"/tmp/voice-{n}.wav",
                    "label": f"voice-{n}",
                }
                for n in (1, 2)
            ]
        )
    )

    class _FailingCreateStore(JobStore):
        def create(self, job: Job) -> Job:
            if job.id == "session-2":
                raise OSError("disk full while writing session-2")
            return super().create(job)

    monkeypatch.setattr(migrate_cmd, "JobStore", _FailingCreateStore)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert any("session-2" in error for error in summary.errors)
    # With no pre-existing database there is nothing to roll back to, so the
    # partial rebuild is kept and the count matches what persisted in it.
    assert summary.jobs_indexed == 1
    store = JobStore(tmp_path)
    assert store.get("session-1") is not None
    assert store.get("session-2") is None


def test_restore_job_db_files_survives_a_mid_loop_failure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "jobs.db"
    wal_path = tmp_path / "jobs.db-wal"
    (tmp_path / "jobs.db.bak").write_bytes(b"db-backup")
    (tmp_path / "jobs.db-wal.bak").write_bytes(b"wal-backup")
    backups = [
        (db_path, tmp_path / "jobs.db.bak"),
        (wal_path, tmp_path / "jobs.db-wal.bak"),
    ]

    real_replace = Path.replace

    def flaky_replace(self: Path, target: Path) -> Path:
        if self.name == "jobs.db.bak":
            raise OSError("permission denied")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", flaky_replace)

    failures = migrate_cmd._restore_job_db_files(backups)

    # The failing file is reported and its backup left in place...
    assert len(failures) == 1
    assert "jobs.db.bak" in failures[0]
    assert (tmp_path / "jobs.db.bak").read_bytes() == b"db-backup"
    # ...while the rest of the restore still happens.
    assert wal_path.read_bytes() == b"wal-backup"
    assert not (tmp_path / "jobs.db-wal.bak").exists()


def test_failed_rebuild_without_backup_removes_partial_artifacts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text("[]")
    # No pre-existing jobs.db, so there is no backup to restore from.

    def _fail_store(root: Path) -> JobStore:
        (root / "jobs.db").write_bytes(b"partial")
        raise OSError("cannot open db")

    monkeypatch.setattr(migrate_cmd, "JobStore", _fail_store)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert any("cannot open db" in error for error in summary.errors)
    # The half-written rebuild artifact does not linger.
    assert not (tmp_path / "jobs.db").exists()


def _rebuild(root: Path):
    (root / "history.json").write_text("[]")
    return migrate_storage(
        history_path=root / "history.json",
        sessions_root=root / "sessions",
        jobs_root=root,
        rebuild_index=True,
    )


def _store_with_a_remembered_delete(root: Path) -> JobStore:
    store = JobStore(root)
    for job_id in ("gone", "kept"):
        store.create(Job.new(id=job_id, label="Take").with_updates(status="done", phase="done"))
    assert store.delete("gone", remember=True)
    return store


def _deleted_ids(root: Path) -> list[str]:
    return sorted(job_id for job_id, _at in deleted_jobs.read_rows(root / "jobs.db"))


def test_a_rebuild_killed_after_its_new_database_opened_recovers_the_original(
    tmp_path: Path,
) -> None:
    _store_with_a_remembered_delete(tmp_path)
    for path in sorted(tmp_path.glob("jobs.db*")):
        path.replace(path.with_name(f"{path.name}.bak"))
    JobStore(tmp_path)  # the empty database the killed run had just opened

    summary = _rebuild(tmp_path)

    assert summary.errors == ()
    assert _deleted_ids(tmp_path) == ["gone"]
    assert not list(tmp_path.glob("jobs.db*.bak"))
    indexed, _cursor = JobStore(tmp_path).list()
    assert [job.id for job in indexed] == ["kept"]

    again = _rebuild(tmp_path)

    assert again.errors == ()
    assert _deleted_ids(tmp_path) == ["gone"]
    indexed, _cursor = JobStore(tmp_path).list()
    assert [job.id for job in indexed] == ["kept"]


def test_a_rebuild_killed_inside_the_backup_loop_keeps_the_original_wal(
    tmp_path: Path,
) -> None:
    db = tmp_path / "jobs.db"
    # A read begun on the empty database keeps every later write in the -wal file: neither
    # a delete nor the last store connection to close can move them to the main file.
    holder = sqlite3.connect(db, isolation_level=None)
    try:
        holder.execute("PRAGMA journal_mode = WAL")
        holder.execute("BEGIN")
        holder.execute("SELECT 1 FROM sqlite_master").fetchall()
        _store_with_a_remembered_delete(tmp_path)
        snapshot = tmp_path / "snapshot"
        snapshot.mkdir()
        shutil.copy2(db, snapshot / "jobs.db")
        shutil.copy2(tmp_path / "jobs.db-wal", snapshot / "jobs.db-wal")
    finally:
        holder.close()
    for path in tmp_path.glob("jobs.db*"):
        path.unlink()
    # Everything lives in the -wal file: the main file alone has not even got the table.
    main_only = tmp_path / "main-only"
    main_only.mkdir()
    shutil.copy2(snapshot / "jobs.db", main_only / "jobs.db")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        deleted_jobs.read_rows(main_only / "jobs.db")
    shutil.copy2(snapshot / "jobs.db", tmp_path / "jobs.db.bak")
    shutil.copy2(snapshot / "jobs.db-wal", tmp_path / "jobs.db-wal")

    summary = _rebuild(tmp_path)

    assert summary.errors == ()
    assert _deleted_ids(tmp_path) == ["gone"]
    assert not list(tmp_path.glob("jobs.db*.bak"))


def test_a_backup_that_cannot_be_put_back_stops_the_rebuild_before_it_overwrites_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "jobs.db.bak").write_bytes(b"original-database")
    real_replace = Path.replace

    def _refuse_bak(self: Path, target: Path) -> Path:
        if self.name.endswith(".bak"):
            raise PermissionError("read-only")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", _refuse_bak)

    summary = _rebuild(tmp_path)

    assert len(summary.errors) == 1
    assert "could not be put back, so nothing was rebuilt" in summary.errors[0]
    assert (tmp_path / "jobs.db.bak").read_bytes() == b"original-database"
    assert not (tmp_path / "jobs.db").exists()


def test_a_rebuild_refuses_while_a_server_holds_the_root(tmp_path: Path) -> None:
    _store_with_a_remembered_delete(tmp_path)
    gc.collect()  # close the store's connection so jobs.db is settled
    before = (tmp_path / "jobs.db").read_bytes()
    server = try_lock_root(tmp_path, shared=True)
    assert server is not None
    with server:
        summary = _rebuild(tmp_path)

    assert summary.errors == (
        f"A Vocal Analyzer server is using {tmp_path}; stop it and run the rebuild again",
    )
    assert (tmp_path / "jobs.db").read_bytes() == before
    assert not list(tmp_path.glob("jobs.db*.bak"))
