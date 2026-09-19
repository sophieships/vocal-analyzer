from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from vocal_analyzer.cli import migrate_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.cli.migrate_cmd import WEB_SCHEMA_VERSION, migrate_storage
from vocal_analyzer.models.session import SCHEMA_VERSION as SESSION_SCHEMA_VERSION
from vocal_analyzer.storage.jobs import Job, JobStore

runner = CliRunner()


def _write_legacy_session_tree(tmp_path: Path) -> tuple[Path, Path]:
    history_path = tmp_path / "history.json"
    sessions_root = tmp_path / "sessions"
    session_id = "session-1"
    history_path.write_text(
        json.dumps(
            [
                {
                    "schema_version": "1",
                    "id": session_id,
                    "timestamp": "2026-01-01T00:00:00+00:00",
                    "file_path": "/tmp/voice.wav",
                    "label": "voice",
                    "result": {},
                }
            ]
        )
    )
    session_dir = sessions_root / session_id
    session_dir.mkdir(parents=True)
    (session_dir / "web_result.json").write_text(
        json.dumps({"schema_version": "1", "analysis": {"pitch": {}}})
    )
    (session_dir / "audio.wav").write_bytes(b"RIFF")
    return history_path, sessions_root


def test_migrate_storage_upgrades_versions_and_rebuilds_index(tmp_path: Path) -> None:
    history_path, sessions_root = _write_legacy_session_tree(tmp_path)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=sessions_root,
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert summary.errors == ()
    assert summary.history_upgraded == 1
    assert summary.web_results_upgraded == 1
    assert summary.jobs_indexed == 1
    assert not history_path.exists()
    retired = history_path.with_suffix(".json.retired")
    assert json.loads(retired.read_text())[0]["schema_version"] == SESSION_SCHEMA_VERSION
    assert (
        json.loads((sessions_root / "session-1" / "web_result.json").read_text())["schema_version"]
        == WEB_SCHEMA_VERSION
    )
    job = JobStore(tmp_path).get("session-1")
    assert job is not None
    assert job.status == "done"
    assert job.result == {"analysis": {"pitch": {}}}


def test_rebuild_index_backfills_headline_columns(tmp_path: Path) -> None:
    """`migrate --rebuild-index` caches headline scalars on the rebuilt rows.

    Existing sessions get their denormalized headline columns populated from the
    result blob, so the session listing serves them without a blob read.
    """
    history_path = tmp_path / "history.json"
    sessions_root = tmp_path / "sessions"
    history_path.write_text(
        json.dumps(
            [
                {
                    "schema_version": SESSION_SCHEMA_VERSION,
                    "id": "session-hl",
                    "timestamp": "2026-01-01T00:00:00+00:00",
                    "file_path": "/tmp/voice.wav",
                    "label": "voice",
                    "result": {},
                }
            ]
        )
    )
    session_dir = sessions_root / "session-hl"
    session_dir.mkdir(parents=True)
    (session_dir / "web_result.json").write_text(
        json.dumps(
            {
                "schema_version": WEB_SCHEMA_VERSION,
                "metrics": [
                    {"key": "f0", "value": 187.5},
                    {"key": "formant_dispersion", "value": 1180.0},
                    {"key": "pitch_expressiveness", "value": 4.25},
                    {"key": "duration_seconds", "value": 12.5},
                ],
            }
        )
    )

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=sessions_root,
        jobs_root=tmp_path,
        rebuild_index=True,
    )
    assert summary.errors == ()
    assert summary.jobs_indexed == 1

    store = JobStore(tmp_path)
    row = store._connect().execute(
        """
        SELECT headline_f0, headline_formant_dispersion,
               headline_pitch_expressiveness, duration_seconds
        FROM jobs WHERE id = ?
        """,
        ("session-hl",),
    ).fetchone()
    assert row["headline_f0"] == 187.5
    assert row["headline_formant_dispersion"] == 1180.0
    assert row["headline_pitch_expressiveness"] == 4.25
    assert row["duration_seconds"] == 12.5

    # And the listing reads exactly those cached scalars.
    sessions, _ = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10
    )
    assert len(sessions) == 1
    assert sessions[0].headlines == {
        "f0": 187.5,
        "formant_dispersion": 1180.0,
        "pitch_expressiveness": 4.25,
    }
    assert sessions[0].duration_seconds == 12.5


def test_migrate_storage_dry_run_does_not_write(tmp_path: Path) -> None:
    history_path, sessions_root = _write_legacy_session_tree(tmp_path)

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=sessions_root,
        jobs_root=tmp_path,
        dry_run=True,
        rebuild_index=True,
    )

    assert summary.history_upgraded == 1
    assert json.loads(history_path.read_text())[0]["schema_version"] == "1"
    assert not (tmp_path / "jobs.db").exists()


def test_migrate_storage_reports_corrupt_history(tmp_path: Path) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text("{not json")

    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
    )

    assert summary.errors
    assert str(history_path) in summary.errors[0]


def test_rebuild_index_preserves_existing_job_blobs(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(
        Job.new(id="post-migration", filename="voice.wav", label="voice.wav").with_updates(
            status="done", phase="done", result={"analysis": {"pitch": {}}}
        )
    )
    (tmp_path / "history.json").write_text("[]")

    summary = migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert summary.errors == ()
    assert summary.jobs_indexed == 1
    assert JobStore(tmp_path).get("post-migration") is not None


def test_rebuild_index_skips_deferred_deletion_trash(tmp_path: Path) -> None:
    """A '<id>.deleting-<nonce>' directory is a delete awaiting its rmtree;
    re-indexing its blob would resurrect an unplayable session row that the
    next sweep then strands (it removes the trash but not the row)."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="keeper01", input={}))
    trash = tmp_path / "jobs" / "dead0001.deleting-cafef00d"
    trash.mkdir()
    (trash / "job.json").write_text(
        (tmp_path / "jobs" / "keeper01" / "job.json").read_text().replace("keeper01", "dead0001")
    )
    (tmp_path / "history.json").write_text("[]")

    summary = migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert summary.errors == ()
    rebuilt = JobStore(tmp_path)
    assert rebuilt.get("keeper01") is not None
    assert rebuilt.get("dead0001") is None


def test_rebuild_index_keeps_ids_that_merely_contain_the_trash_infix(
    tmp_path: Path,
) -> None:
    """Only the exact '<id>.deleting-<8 hex>' shape is deletion trash; a
    legitimate preserved id that happens to contain '.deleting-' must still
    be rebuilt, not silently dropped."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="legit.deleting-user", input={}))
    (tmp_path / "history.json").write_text("[]")

    summary = migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert summary.errors == ()
    assert summary.jobs_indexed == 1
    assert JobStore(tmp_path).get("legit.deleting-user") is not None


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


def test_migrate_command_is_registered() -> None:
    result = runner.invoke(app, ["migrate", "--help"])

    assert result.exit_code == 0


def test_rebuild_index_clears_stale_delete_intent_markers(tmp_path: Path) -> None:
    """A rebuilt job is live again by definition: a marker left by a delete
    the index-losing crash aborted must not survive the recovery and re-arm
    the sweep against a second index loss."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="revive01", input={}))
    marker = tmp_path / "jobs" / "revive01" / ".delete-intent"
    marker.touch()
    del store
    (tmp_path / "jobs.db").unlink()
    (tmp_path / "history.json").write_text("[]")

    summary = migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert summary.errors == ()
    assert JobStore(tmp_path).get("revive01") is not None
    assert not marker.exists()


def test_rebuild_after_delete_does_not_reimport_history_or_leave_audio(tmp_path):
    history_path, sessions_root = _write_legacy_session_tree(tmp_path)
    kwargs = dict(history_path=history_path, sessions_root=sessions_root,
                  jobs_root=tmp_path, rebuild_index=True)
    assert not migrate_storage(**kwargs).errors
    store = JobStore(tmp_path)
    assert store.delete("session-1")
    assert not (sessions_root / "session-1").exists()
    assert not migrate_storage(**kwargs).errors
    assert JobStore(tmp_path).get("session-1") is None


def test_rebuild_prefers_newer_job_blob_to_legacy_history(tmp_path):
    history_path, sessions_root = _write_legacy_session_tree(tmp_path)
    store = JobStore(tmp_path)
    store.create(Job.new(id="session-1", label="newer").with_updates(
        status="done", result={"newer": True},
    ))
    summary = migrate_storage(history_path=history_path, sessions_root=sessions_root,
                              jobs_root=tmp_path, rebuild_index=True)
    assert not summary.errors
    restored = JobStore(tmp_path).get("session-1")
    assert restored.label == "newer"
    assert restored.result == {"newer": True}


def test_rebuild_honors_delete_receipt_with_legacy_history_and_leftover_blob(tmp_path, monkeypatch):
    history_path, sessions_root = _write_legacy_session_tree(tmp_path)
    store = JobStore(tmp_path)
    store.create(Job.new(id="session-1").with_updates(status="done"))
    monkeypatch.setattr(store, "_remove_job_dir", lambda path: None)
    assert store.delete("session-1")
    assert (store.jobs_dir / "session-1/job.json").exists()
    summary = migrate_storage(history_path=history_path, sessions_root=sessions_root,
                              jobs_root=tmp_path, rebuild_index=True)
    assert not summary.errors
    assert JobStore(tmp_path).get("session-1") is None
