"""A failed analysis brought back by a restore: how long it is kept, and when it stays away."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_web.conftest import analysis_client
from tests.test_web.installed_backup_fixture import _job_with_audio, isolate, restore
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web import job_maintenance
from vocal_analyzer.web.app import create_app

LONG_AGO = "2020-01-01T10:00:00+00:00"


@pytest.fixture
def backup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> bytes:
    """A backup that holds "failed", a recording whose analysis failed years ago."""
    store = isolate(monkeypatch, tmp_path / "other").store
    failed = Job.new(id="failed", input={}, filename="take.wav").with_updates(
        status="error",
        phase="error",
        error={"code": "analysis_failed", "message": "No"},
        created_at=LONG_AGO,
        updated_at=LONG_AGO,
    )
    _job_with_audio(store, failed, b"\x02" * 500)
    # No context manager: opening the app would already clear away a failure this old.
    return TestClient(create_app(job_store=store)).get("/api/v1/backup").content


def test_an_old_failed_recording_is_kept_for_the_whole_retention_time_after_a_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backup: bytes
) -> None:
    here = isolate(monkeypatch, tmp_path / "here").store
    with analysis_client(here) as client:
        assert restore(client, backup).json()["added"]["unfinished_analyses"] == 1

        job_maintenance.prune_errored_jobs(retention_days=14)

    restored = here.get("failed")
    assert restored is not None
    # The recording keeps its own date; only the 14 days count from the restore.
    assert restored.created_at == LONG_AGO


def test_a_failed_recording_deleted_here_is_not_brought_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backup: bytes
) -> None:
    here = isolate(monkeypatch, tmp_path / "here").store
    with analysis_client(here) as client:
        assert restore(client, backup).json()["added"]["unfinished_analyses"] == 1
        assert client.delete("/api/v1/sessions/failed").status_code == 204

        again = restore(client, backup).json()

    assert again["added"]["unfinished_analyses"] == 0
    assert again["skipped"]["unfinished_analyses"] == 1
    assert here.get("failed") is None
