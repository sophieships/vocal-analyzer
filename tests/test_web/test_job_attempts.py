"""Worker generation races use real stores, disk blobs, and thread barriers."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest

from vocal_analyzer.storage.jobs import Job, JobStore
from vocal_analyzer.web import analysis_runtime as runtime
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings


@pytest.mark.parametrize("late_error", [False, True])
@pytest.mark.parametrize("restart", [False, True])
def test_expired_worker_cannot_replace_retry(tmp_path, monkeypatch, late_error, restart):
    store = JobStore(tmp_path)
    store.create(Job.new(id="race"))
    first = store.submit("race")
    monkeypatch.setattr(runtime, "_job_store", store)
    paused, release = threading.Event(), threading.Event()

    def old_worker():
        paused.set()
        assert release.wait(10)
        assert not runtime._update_job("race", attempt=first.attempt, progress="old")
        runtime._mark_job_terminal(
            "race",
            attempt=first.attempt,
            status="error" if late_error else "done",
            error="old failure" if late_error else None,
            result=None if late_error else {"winner": "A"},
        )
        with store.attempt_sidecar("race", first.attempt) as active:
            assert not active

    with ThreadPoolExecutor(max_workers=1) as executor:
        old = executor.submit(old_worker)
        assert paused.wait(10)
        runtime._flip_stale_job_to_error("race", from_status="queued")
        if restart:
            store = JobStore(tmp_path)
            monkeypatch.setattr(runtime, "_job_store", store)
        second = store.submit("race")
        runtime._mark_job_terminal(
            "race", attempt=second.attempt, status="done", result={"winner": "B"}
        )
        before = {p.name: p.read_bytes() for p in (tmp_path / "jobs/race").iterdir()}
        release.set()
        old.result(timeout=10)
    assert store.get("race").status == "done"
    assert store.get("race").result == {"winner": "B"}
    assert before == {p.name: p.read_bytes() for p in (tmp_path / "jobs/race").iterdir()}


def test_deleted_worker_does_not_recreate_sidecars(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    store.create(Job.new(id="gone"))
    first = store.submit("gone")
    monkeypatch.setattr(runtime, "_job_store", store)
    assert store.delete("gone")
    runtime._mark_job_terminal("gone", attempt=first.attempt, status="done", result={"old": True})
    with store.attempt_sidecar("gone", first.attempt) as active:
        assert not active
    assert not (tmp_path / "jobs/gone").exists()
    assert store.get("gone") is None


def test_executor_failure_fences_previous_worker(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    store.create(Job.new(id="retry"))
    old = store.submit("retry")
    monkeypatch.setattr(runtime, "_job_store", store)
    monkeypatch.setattr(runtime, "_executor", Mock(submit=Mock(side_effect=RuntimeError("closed"))))
    with pytest.raises(RuntimeError, match="closed"):
        runtime._submit_analysis(
            "retry", Path("audio.wav"), runtime._plan_analysis(AnalysisSettings())
        )
    failed = store.get("retry")
    assert failed.status == "error"
    assert failed.attempt > old.attempt
    assert not runtime._update_job("retry", attempt=old.attempt, status="done")


@pytest.mark.parametrize("error_type", [OSError, sqlite3.OperationalError])
def test_failed_fenced_write_preserves_previous_blobs(tmp_path, monkeypatch, error_type):
    store = JobStore(tmp_path)
    store.create(Job.new(id="persist"))
    job = store.submit("persist")
    before = (tmp_path / "jobs/persist/job.json").read_bytes()
    original = store._write_blob

    def fail_after_write(updated):
        original(updated)
        raise error_type("injected")

    monkeypatch.setattr(store, "_write_blob", fail_after_write)
    with pytest.raises(error_type, match="injected"):
        store.update(
            "persist", expected_attempt=job.attempt, status="done", result={"partial": True}
        )
    assert store.get("persist").status == "queued"
    assert (tmp_path / "jobs/persist/job.json").read_bytes() == before
    assert not (tmp_path / "jobs/persist/result.json").exists()


def test_completion_serializes_result_once(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    store.create(Job.new(id="once"))
    job = store.submit("once")
    monkeypatch.setattr(runtime, "_job_store", store)
    from vocal_analyzer.storage import jobs

    original = jobs.atomic_write_text
    written = []

    def capture(path, payload, **kwargs):
        written.append(path.name)
        original(path, payload, **kwargs)

    monkeypatch.setattr(jobs, "atomic_write_text", capture)
    runtime._mark_job_terminal("once", attempt=job.attempt, status="done", result={"ok": True})
    assert written.count("result.json") == 1
    assert store.get("once").status == "done"


def test_readers_never_observe_half_completed_result(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    store.create(Job.new(id="atomic"))
    job = store.submit("atomic")
    written, release = threading.Event(), threading.Event()
    original = store._write_blob

    def pause_after_blob(updated):
        original(updated)
        written.set()
        assert release.wait(10)

    monkeypatch.setattr(store, "_write_blob", pause_after_blob)
    with ThreadPoolExecutor(max_workers=2) as executor:
        completion = executor.submit(
            store.update, "atomic", expected_attempt=job.attempt,
            status="done", result={"complete": True},
        )
        assert written.wait(10)
        reader = executor.submit(store.get, "atomic")
        assert not reader.done()
        release.set()
        completion.result(timeout=10)
        observed = reader.result(timeout=10)
    assert observed.status == "done"
    assert observed.result == {"complete": True}


@pytest.mark.parametrize("operation", ["complete", "error", "committed"])
def test_process_exit_recovers_blob_and_row_transaction(tmp_path, operation):
    import subprocess
    import sys
    import textwrap

    store = JobStore(tmp_path)
    store.create(Job.new(id="crash"))
    attempt = store.submit("crash").attempt
    store.update("crash", expected_attempt=attempt, status="done", result={"winner": "old"})
    script = textwrap.dedent('''
        import os
        import sys
        from pathlib import Path
        from vocal_analyzer.storage.jobs import JobStore

        store = JobStore(Path(sys.argv[1]))
        operation = sys.argv[2]
        if operation == "committed":
            original_unlink = Path.unlink
            def crash_at_cleanup(path, *args, **kwargs):
                if path.parent.name == "job-transactions" and path.suffix == ".json":
                    os._exit(73)
                return original_unlink(path, *args, **kwargs)
            Path.unlink = crash_at_cleanup
        else:
            original_write = store._write_blob
            def crash_after_blob(job):
                original_write(job)
                os._exit(73)
            store._write_blob = crash_after_blob
        if operation == "error":
            store.update("crash", status="error", error={"code": "injected"})
        else:
            store.update("crash", status="done", result={"winner": "new"})
    ''')
    process = subprocess.run([sys.executable, "-c", script, str(tmp_path), operation], timeout=15)
    assert process.returncode == 73
    reopened = JobStore(tmp_path)
    job = reopened.get("crash")
    row = reopened._connect().execute(
        "SELECT status, attempt FROM jobs WHERE id = ?", ("crash",)
    ).fetchone()
    assert job.status == row["status"] == "done"
    assert job.attempt == row["attempt"] == attempt
    assert job.result == {"winner": "new" if operation == "committed" else "old"}
    assert reopened.update("crash", expected_attempt=job.attempt, message="still writable")
    assert not list((tmp_path / "job-transactions").glob("*.json"))


def test_blob_recovery_rejects_paths_outside_data_root(tmp_path):
    import json

    store = JobStore(tmp_path)
    journal = tmp_path / "job-transactions" / "invalid.json"
    journal.parent.mkdir(exist_ok=True)
    journal.write_text(json.dumps({"../outside.txt": "do not write"}))
    with pytest.raises(ValueError, match="escapes the data root"):
        store.get("missing")
    assert journal.exists()
    assert not (tmp_path.parent / "outside.txt").exists()


def test_committed_journal_cleanup_can_race_with_next_writer(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    journal = tmp_path / "job-transactions" / "previous.json"
    journal.parent.mkdir(exist_ok=True)
    journal.write_text("{}")
    conn = store._connect()
    conn.execute("INSERT INTO blob_commits (id) VALUES (?)", (journal.stem,))
    conn.commit()
    original_unlink = Path.unlink
    raced = []

    def previous_writer_finishes_cleanup(path, *args, **kwargs):
        if path == journal and not raced:
            raced.append(True)
            original_unlink(path)
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", previous_writer_finishes_cleanup)
    assert store.get("missing") is None
    assert raced
    assert not journal.exists()
    assert conn.execute("SELECT COUNT(*) FROM blob_commits").fetchone()[0] == 0
