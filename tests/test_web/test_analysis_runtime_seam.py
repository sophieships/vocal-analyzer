"""The installed app uses the supplied job store and executor throughout a run."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import ExitStack
from threading import Barrier, Event
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests.helpers.web_api import _enter_analysis_patches, _upload
from vocal_analyzer.engine.audio import AudioLoadError
from vocal_analyzer.storage import job_storage
from vocal_analyzer.storage.atomic import try_lock_root
from vocal_analyzer.storage.backup_archive import read_archive
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.analysis_workers import resolve_analysis_workers
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.events import JobEventBus

RECORD_ID = "7a1c2e3d-4b5f-4a6e-8c9d-0e1f2a3b4c5d"
JOB_ID = "c5c4bcb53d8152a7ad393dc53e4ae393"


def test_upload_runs_and_persists_on_supplied_resources(analysis_store: JobStore) -> None:
    with (
        ThreadPoolExecutor(max_workers=1) as executor,
        ExitStack() as patches,
        TestClient(create_app(job_store=analysis_store, executor=executor)) as client,
    ):
        _enter_analysis_patches(patches)
        submit = patches.enter_context(patch.object(executor, "submit", wraps=executor.submit))
        response = _upload(client, filename="take.wav", sibilant_method="off")
        assert response.status_code == 200
        submit.assert_called_once()
        job_id = response.json()["job_id"]
        # This runs after the analysis on the single worker.
        executor.submit(lambda: None).result(timeout=5)

        response = client.get(f"/api/v1/jobs/{job_id}")
        assert response.status_code == 200
        assert response.json()["status"] == "done"

    stored = JobStore(analysis_store.root).get(job_id)
    assert stored is not None and stored.result is not None
    assert (stored.filename, stored.status, stored.attempt) == ("take.wav", "done", 1)
    assert stored.result["analysis_settings"]["sibilant_method"] == "off"


def test_backup_exports_recordings_in_the_supplied_store(
    analysis_store: JobStore, tmp_path
) -> None:
    analysis_store.create(
        Job.new(id="morning", input={}, filename="take.wav").with_updates(
            status="done", phase="done", label="Morning take"
        )
    )

    with TestClient(create_app(job_store=analysis_store)) as client:
        response = client.get("/api/v1/backup")

    assert response.status_code == 200
    backup = tmp_path / "recordings.vab"
    backup.write_bytes(response.content)
    sessions = read_archive(backup).manifest["sessions"]
    assert [(row["session"]["id"], row["session"]["label"]) for row in sessions] == [
        ("morning", "Morning take")
    ]


def test_startup_recovers_abandoned_jobs_in_the_supplied_store(analysis_store: JobStore) -> None:
    analysis_store.create(Job.new(id="interrupted", input={}, filename="take.wav"))

    with TestClient(create_app(job_store=analysis_store)) as client:
        assert try_lock_root(analysis_store.root, shared=False) is None
        response = client.get("/api/v1/jobs/interrupted")

    assert response.status_code == 200
    assert response.json()["status"] == "error"
    assert response.json()["error"]["message"] == "Process restarted before analysis completed."


def test_job_events_stay_in_the_store_that_published_them(analysis_store, tmp_path, monkeypatch):
    other_store = JobStore(tmp_path / "other-store")
    reading, finish_first = Event(), Event()
    subscribe = JobEventBus.subscribe

    def subscribe_to_job(bus, job_id):
        subscriber = subscribe(bus, job_id)
        get = subscriber.get

        def get_event(*args, **kwargs):
            reading.set()
            return get(*args, **kwargs)

        monkeypatch.setattr(subscriber, "get", get_event)
        return subscriber

    def fail_audio(path):
        if path.is_relative_to(analysis_store.root):
            assert finish_first.wait(timeout=10)
            raise AudioLoadError("First take could not be opened.")
        raise AudioLoadError("Second take could not be opened.")

    monkeypatch.setattr(JobEventBus, "subscribe", subscribe_to_job)
    monkeypatch.setattr(analysis_runtime, "load_audio", fail_audio)
    with (
        ThreadPoolExecutor(max_workers=1) as first_worker,
        ThreadPoolExecutor(max_workers=1) as second_worker,
        ThreadPoolExecutor(max_workers=1) as reader,
        TestClient(create_app(job_store=analysis_store, executor=first_worker)) as first,
        TestClient(create_app(job_store=other_store, executor=second_worker)) as second,
    ):
        try:
            response = _upload(first, filename="first.wav", record_id=RECORD_ID)
            assert response.json() == {"job_id": JOB_ID}
            stream = reader.submit(first.get, f"/api/v1/jobs/{JOB_ID}/events")
            assert reading.wait(timeout=5)

            response = _upload(second, filename="second.wav", record_id=RECORD_ID)
            assert response.json() == {"job_id": JOB_ID}
            second_worker.submit(lambda: None).result(timeout=5)
        finally:
            finish_first.set()

        events = stream.result(timeout=5).text
        assert "First take could not be opened." in events
        assert "Second take could not be opened." not in events


def test_watchdog_recovers_a_stranded_job_in_another_store(analysis_store, tmp_path, monkeypatch):
    other_store = JobStore(tmp_path / "other-store")
    started, finish = Event(), Event()

    def fail_audio(_path):
        started.set()
        assert finish.wait(timeout=10)
        raise AudioLoadError("Take could not be opened.")

    monkeypatch.setattr(analysis_runtime, "load_audio", fail_audio)
    with (
        ThreadPoolExecutor(max_workers=1) as executor,
        TestClient(create_app(job_store=analysis_store, executor=executor)) as first,
        TestClient(create_app(job_store=other_store)) as second,
    ):
        try:
            assert _upload(first, record_id=RECORD_ID).json() == {"job_id": JOB_ID}
            assert started.wait(timeout=5)
            other_store.create(
                Job.new(id=JOB_ID, input={}, filename="stranded.wav").with_updates(
                    attempt=1, updated_at="2000-01-01T00:00:00+00:00"
                )
            )

            job = second.get(f"/api/v1/jobs/{JOB_ID}").json()
            assert job["status"] == "error"
            assert job["error"]["message"] == (
                "Analysis stalled after 30 minutes with no progress. "
                "Try a shorter recording or a smaller whisper model, then re-run."
            )
            assert first.get(f"/api/v1/jobs/{JOB_ID}").json()["status"] == "queued"
        finally:
            finish.set()


@pytest.mark.parametrize("injected_executor", [False, True], ids=["default", "injected"])
def test_shutdown_drains_accepted_jobs_before_releasing_the_root(
    analysis_store, monkeypatch, injected_executor
):
    monkeypatch.setattr(job_storage, "DEFAULT_ROOT", analysis_store.root)
    worker_count = 1 if injected_executor else resolve_analysis_workers()
    workers_started = Barrier(worker_count + 1)
    finish_first = Event()
    shutdown_started = Event()

    def fail_audio(path):
        if path.read_bytes() == b"RIFF-first-WAVE":
            workers_started.wait(timeout=5)
            assert finish_first.wait(timeout=10)
            raise AudioLoadError("Could not open the first take.")
        raise AudioLoadError("Could not open the second take.")

    monkeypatch.setattr(analysis_runtime, "load_audio", fail_audio)
    with (
        ThreadPoolExecutor(max_workers=1) as executor,
        ThreadPoolExecutor(max_workers=1) as lifespan,
        ExitStack() as clients,
    ):
        app = (
            create_app(job_store=analysis_store, executor=executor)
            if injected_executor
            else create_app()
        )
        app.router.on_shutdown.insert(0, shutdown_started.set)
        client = clients.enter_context(TestClient(app))
        try:
            running_ids = []
            for _ in range(worker_count):
                first = _upload(client, filename="first.wav", content=b"RIFF-first-WAVE")
                assert first.status_code == 200
                running_ids.append(first.json()["job_id"])
            workers_started.wait(timeout=5)
            second = _upload(client, filename="second.wav")
            assert second.status_code == 200

            stopped = lifespan.submit(clients.pop_all().close)
            assert shutdown_started.wait(timeout=5)
            with pytest.raises(TimeoutError):
                stopped.result(timeout=0.2)
            assert try_lock_root(analysis_store.root, shared=False) is None
        finally:
            finish_first.set()

        stopped.result(timeout=5)
        for job_id in running_ids:
            first_job = analysis_store.get(job_id)
            assert first_job.status == "error"
            assert first_job.error["message"] == "Could not open the first take."
        second_job = analysis_store.get(second.json()["job_id"])
        assert second_job.status == "error"
        assert second_job.error["message"] == "Could not open the second take."
        rebuild = try_lock_root(analysis_store.root, shared=False)
        assert rebuild is not None
        rebuild.close()

        if injected_executor:
            with pytest.raises(RuntimeError, match="cannot schedule new futures after shutdown"):
                executor.submit(lambda: None)
        else:
            with TestClient(create_app()) as next_client:
                upload = _upload(next_client)
                assert upload.status_code == 200
            assert analysis_store.get(upload.json()["job_id"]).status == "error"
