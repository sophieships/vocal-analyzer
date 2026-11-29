"""The installed app uses the supplied job store and executor throughout a run."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests.helpers.web_api import _enter_analysis_patches, _upload
from vocal_analyzer.storage.atomic import try_lock_root
from vocal_analyzer.storage.backup_archive import read_archive
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.app import create_app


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


def test_app_shutdown_closes_the_supplied_executor(analysis_store: JobStore) -> None:
    with ThreadPoolExecutor(max_workers=1) as executor:
        with TestClient(create_app(job_store=analysis_store, executor=executor)):
            executor.submit(lambda: None).result(timeout=5)

        with pytest.raises(RuntimeError, match="cannot schedule new futures after shutdown"):
            executor.submit(lambda: None)
