"""Server start settles a goal profile nobody chose, before the first upload."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import REPORT, isolate
from vocal_analyzer.config import load_config
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web.app import create_app


def test_start_with_saved_sessions_settles_on_the_feminine_reference(
    tmp_path, monkeypatch
) -> None:
    installed = isolate(monkeypatch, tmp_path / "here")
    installed.store.create(
        Job.new(id="session1", filename="take.wav").with_updates(
            status="done", phase="done", result=REPORT
        )
    )

    with TestClient(create_app(job_store=installed.store)):
        pass

    config = load_config()
    assert config.goal_profile_origin == "legacy_default"
    assert config.goal_profile == "feminine_reference"
    assert config.goal_profile_chosen is True


def test_start_without_saved_sessions_settles_on_tracking_only(tmp_path, monkeypatch) -> None:
    installed = isolate(monkeypatch, tmp_path / "here")

    with TestClient(create_app(job_store=installed.store)):
        pass

    config = load_config()
    assert config.goal_profile_origin == "tracking_default"
    assert config.goal_profile_chosen is False
