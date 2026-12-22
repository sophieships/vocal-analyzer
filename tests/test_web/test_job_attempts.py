"""Worker generation races use real stores, disk blobs, and thread barriers."""

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from vocal_analyzer.storage.job_rows import Job, JobStatus
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.session_embeddings import load_session_embedding
from vocal_analyzer.web import analysis_runtime as runtime
from vocal_analyzer.web import job_maintenance, session_embedding_sidecar
from vocal_analyzer.web.analysis_workers import AnalysisResources
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings


def _start(store: JobStore, job_id: str, status: JobStatus = "queued", attempt: int = 0) -> Job:
    """Queue the job under a new attempt and let its worker begin analyzing."""
    queued = store.advance(job_id, expect=(status, attempt), to="queued", bump_attempt=True)
    assert queued is not None
    running = store.advance(job_id, expect=("queued", queued.attempt), to="analyzing")
    assert running is not None
    return running


@pytest.mark.parametrize("late_error", [False, True])
@pytest.mark.parametrize("restart", [False, True])
def test_expired_worker_cannot_replace_retry(tmp_path, late_error, restart):
    store = JobStore(tmp_path)
    store.create(Job.new(id="race"))
    first = _start(store, "race")
    resources = AnalysisResources(store, executor=None)
    paused, release = threading.Event(), threading.Event()

    def old_worker():
        with resources.bind():
            paused.set()
            assert release.wait(10)
            assert not runtime._update_job(
                "race", expect=("analyzing", first.attempt), to="analyzing", message="old"
            )
            runtime._mark_job_terminal(
                "race",
                expect=("analyzing", first.attempt),
                to="error" if late_error else "done",
                error="old failure" if late_error else None,
                result=None if late_error else {"winner": "A"},
            )
            assert not resources.job_store.attempt_is_current("race", first.attempt)

    with ThreadPoolExecutor(max_workers=1) as executor:
        old = executor.submit(old_worker)
        assert paused.wait(10)
        (scanned,) = store.list_active()
        with resources.bind():
            job_maintenance.flip_stale_job_to_error(scanned)
        next_resources = (
            AnalysisResources(JobStore(tmp_path), executor=None) if restart else resources
        )
        store = next_resources.job_store
        second = _start(store, "race", "error", first.attempt + 1)
        with next_resources.bind():
            runtime._mark_job_terminal(
                "race", expect=("analyzing", second.attempt), to="done", result={"winner": "B"}
            )
        before = {p.name: p.read_bytes() for p in (tmp_path / "jobs/race").iterdir()}
        release.set()
        old.result(timeout=10)
    assert store.get("race").status == "done"
    assert store.get("race").result == {"winner": "B"}
    assert before == {p.name: p.read_bytes() for p in (tmp_path / "jobs/race").iterdir()}


def test_superseded_worker_cannot_replace_retry_speaker_vector(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    retry_store = JobStore(tmp_path)
    store.create(Job.new(id="race"))
    first = _start(store, "race")
    original_save = session_embedding_sidecar.save_speaker_vector

    def save_after_retry(worker_store, *args, **kwargs):
        if worker_store is store:
            failed = retry_store.advance("race", expect=("analyzing", first.attempt), to="error")
            assert failed is not None
            second = _start(retry_store, "race", "error", failed.attempt)
            assert session_embedding_sidecar.save_job_session_embedding(
                retry_store,
                "race",
                attempt=second.attempt,
                embedding=(np.array([0.0, 1.0]), "wespeaker", "LM"),
            )
            assert retry_store.advance("race", expect=("analyzing", second.attempt), to="done")
        return original_save(worker_store, *args, **kwargs)

    monkeypatch.setattr(session_embedding_sidecar, "save_speaker_vector", save_after_retry)

    saved = session_embedding_sidecar.save_job_session_embedding(
        store, "race", attempt=first.attempt, embedding=(np.array([1.0, 0.0]), "wespeaker", "LM")
    )

    assert load_session_embedding(store.session_embedding_path("race")).embedding == (0.0, 1.0)
    assert not saved


def test_deleted_worker_does_not_recreate_sidecars(tmp_path):
    store = JobStore(tmp_path)
    store.create(Job.new(id="gone"))
    first = _start(store, "gone")
    assert store.delete("gone")
    with AnalysisResources(store, executor=None).bind():
        runtime._mark_job_terminal(
            "gone", expect=("analyzing", first.attempt), to="done", result={"old": True}
        )
    assert not store.attempt_is_current("gone", first.attempt)
    assert not (tmp_path / "jobs/gone").exists()
    assert store.get("gone") is None


def test_executor_failure_fences_previous_worker(tmp_path):
    store = JobStore(tmp_path)
    store.create(Job.new(id="retry"))
    old = _start(store, "retry")
    assert store.advance("retry", expect=("analyzing", old.attempt), to="error")
    executor = Mock(spec=ThreadPoolExecutor)
    executor.submit.side_effect = RuntimeError("closed")
    with AnalysisResources(store, executor).bind():
        with pytest.raises(RuntimeError, match="closed"):
            runtime._submit_analysis(
                "retry",
                Path("audio.wav"),
                runtime._plan_analysis(AnalysisSettings()),
                expect=("error", old.attempt + 1),
            )
        failed = store.get("retry")
        assert failed.status == "error"
        assert failed.attempt > old.attempt
        assert not runtime._update_job("retry", expect=("analyzing", old.attempt), to="done")


def test_failed_fenced_row_write_leaves_the_job_unchanged(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    store.create(Job.new(id="persist"))
    job = _start(store, "persist")
    before = (tmp_path / "jobs/persist/job.json").read_bytes()

    def fail_before_write(*_args, **_kwargs):
        raise OSError("injected")

    monkeypatch.setattr(store, "_write_row", fail_before_write)
    with pytest.raises(OSError, match="injected"):
        store.advance(
            "persist", expect=("analyzing", job.attempt), to="done", result={"partial": True}
        )
    assert store.get("persist").status == "analyzing"
    assert (tmp_path / "jobs/persist/job.json").read_bytes() == before
    assert not (tmp_path / "jobs/persist/result.json").exists()


def test_completion_serializes_result_once(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    store.create(Job.new(id="once"))
    job = _start(store, "once")
    from vocal_analyzer.storage import job_storage

    original = job_storage.atomic_write_text
    written = []

    def capture(path, payload, **kwargs):
        written.append(path.name)
        original(path, payload, **kwargs)

    monkeypatch.setattr(job_storage, "atomic_write_text", capture)
    with AnalysisResources(store, executor=None).bind():
        runtime._mark_job_terminal(
            "once", expect=("analyzing", job.attempt), to="done", result={"ok": True}
        )
    assert written.count("result.json") == 1
    assert store.get("once").status == "done"
