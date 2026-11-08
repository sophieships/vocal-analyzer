"""Worker generation races use real stores, disk blobs, and thread barriers."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest

from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime as runtime
from vocal_analyzer.web import job_maintenance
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
        assert not store.attempt_is_current("race", first.attempt)

    with ThreadPoolExecutor(max_workers=1) as executor:
        old = executor.submit(old_worker)
        assert paused.wait(10)
        (scanned,) = store.list_active()
        job_maintenance.flip_stale_job_to_error(scanned)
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
    assert not store.attempt_is_current("gone", first.attempt)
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
def test_failed_fenced_row_write_leaves_the_job_unchanged(tmp_path, monkeypatch, error_type):
    store = JobStore(tmp_path)
    store.create(Job.new(id="persist"))
    job = store.submit("persist")
    before = (tmp_path / "jobs/persist/job.json").read_bytes()

    def fail_before_write(*_args, **_kwargs):
        raise error_type("injected")

    monkeypatch.setattr(store, "_upsert_row", fail_before_write)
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
    from vocal_analyzer.storage import job_storage

    original = job_storage.atomic_write_text
    written = []

    def capture(path, payload, **kwargs):
        written.append(path.name)
        original(path, payload, **kwargs)

    monkeypatch.setattr(job_storage, "atomic_write_text", capture)
    runtime._mark_job_terminal("once", attempt=job.attempt, status="done", result={"ok": True})
    assert written.count("result.json") == 1
    assert store.get("once").status == "done"
