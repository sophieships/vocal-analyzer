"""Deleted sessions leave ``history.json``, and the file retires once every row is live."""

from __future__ import annotations

import json
from pathlib import Path

from vocal_analyzer.cli.migrate_cmd import migrate_storage
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore


def _write_history(root: Path, *session_ids: str) -> Path:
    path = root / "history.json"
    path.write_text(
        json.dumps(
            [
                {"id": session_id, "timestamp": "2026-04-01T00:00:00+00:00", "pitch": {}}
                for session_id in session_ids
            ]
        )
    )
    return path


def _history_ids(path: Path) -> list[str]:
    return [row["id"] for row in json.loads(path.read_text())]


def _deleted_session(store: JobStore, session_id: str) -> None:
    store.create(Job.new(id=session_id, input={}))
    assert store.delete(session_id) is True


def test_deleting_a_session_removes_its_history_row_and_keeps_the_others(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    for session_id in ("live1", "gone1"):
        store.create(Job.new(id=session_id, input={}))
    history = _write_history(tmp_path, "live1", "gone1", "unmatched1")

    assert store.delete("gone1") is True

    assert _history_ids(history) == ["live1", "unmatched1"]
    assert not (tmp_path / "history.json.retired").exists()


def test_the_delete_that_leaves_only_live_rows_retires_the_file(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    for session_id in ("live1", "gone1"):
        store.create(Job.new(id=session_id, input={}))
    _write_history(tmp_path, "live1", "gone1")

    assert store.delete("gone1") is True

    assert not (tmp_path / "history.json").exists()
    assert _history_ids(tmp_path / "history.json.retired") == ["live1"]


def test_startup_sweep_retires_a_file_whose_rows_are_live_or_deleted(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="live1", input={}))
    _deleted_session(store, "gone1")
    _deleted_session(store, "gone2")
    _write_history(tmp_path, "gone1", "live1", "gone2")

    JobStore(tmp_path).sweep_orphan_job_dirs()

    assert not (tmp_path / "history.json").exists()
    assert _history_ids(tmp_path / "history.json.retired") == ["live1"]
    assert list((tmp_path / "deleted-jobs").iterdir()) == []


def test_startup_sweep_keeps_a_file_with_an_unmatched_row(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="live1", input={}))
    _deleted_session(store, "gone1")
    history = _write_history(tmp_path, "gone1", "live1", "unmatched1")

    JobStore(tmp_path).sweep_orphan_job_dirs()

    assert _history_ids(history) == ["live1", "unmatched1"]
    assert not (tmp_path / "history.json.retired").exists()


def test_migrate_retires_a_file_whose_rows_are_live_or_deleted(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="live1", input={}))
    _deleted_session(store, "gone1")
    history = _write_history(tmp_path, "live1", "gone1")

    summary = migrate_storage(
        history_path=history, sessions_root=tmp_path / "sessions", jobs_root=tmp_path
    )

    assert summary.errors == ()
    assert not history.exists()
    assert _history_ids(tmp_path / "history.json.retired") == ["live1"]


def test_an_unreadable_history_file_does_not_fail_the_delete(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="gone1", input={}))
    (tmp_path / "history.json").write_text("{not json")

    assert store.delete("gone1") is True

    assert store.get("gone1") is None
    assert (tmp_path / "history.json").read_text() == "{not json"
