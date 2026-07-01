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
    assert json.loads(history_path.read_text())[0]["schema_version"] == SESSION_SCHEMA_VERSION
    assert (
        json.loads((sessions_root / "session-1" / "web_result.json").read_text())["schema_version"]
        == WEB_SCHEMA_VERSION
    )
    job = JobStore(tmp_path).get("session-1")
    assert job is not None
    assert job.status == "done"
    assert job.result == {"analysis": {"pitch": {}}}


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


def test_migrate_command_is_registered() -> None:
    result = runner.invoke(app, ["migrate", "--help"])

    assert result.exit_code == 0
    assert "Upgrade local storage records" in result.output
