"""The installed app's backup export reads back through the browser version's importer."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import browser_import, isolate, seed
from vocal_analyzer.web import backup_api
from vocal_analyzer.web.app import create_app


@pytest.mark.requires_node
def test_an_exported_backup_imports_into_the_browser_version(tmp_path, monkeypatch) -> None:
    seed(isolate(monkeypatch, tmp_path))
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/backup")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.vocal-analyzer.backup"
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="vocal-analyzer-backup-'
    )
    backup = tmp_path / "installed.vab"
    backup.write_bytes(response.content)

    browser = browser_import(backup)

    assert browser["result"] == {"imported": 2, "skipped": 0}
    assert browser["sessions"] == [
        {
            "id": "session1",
            "label": "Morning",
            "has_audio": True,
            "recordId": "rec-1",
            "audio": 1000,
            "median": 200,
        }
    ]
    # A failed analysis keeps its error and its recording.
    assert browser["jobs"] == [
        {"id": "failed1", "status": "error", "code": "analysis_failed", "audio": 500}
    ]
    assert browser["preferences"]["target_overrides"] == {"pitch": {"low": 165.0, "high": 255.0}}
    assert browser["preferences"]["display"]["resonance_unit"] == "vtl_cm"
    assert browser["goal_profile"] == "feminine_reference"
    assert browser["references"] == ["me"]
    assert browser["embeddings"] == ["session1"]
    # The browser links a practice record to the session whose recordId names it.
    assert browser["practice"] == [{"id": "rec-1", "session_id": "session1"}]


def test_the_backup_temporary_file_is_removed_after_the_download(tmp_path, monkeypatch) -> None:
    seed(isolate(monkeypatch, tmp_path))
    written = []
    original = backup_api.write_temporary_archive

    def recording(*args):
        written.append(original(*args))
        return written[-1]

    monkeypatch.setattr(backup_api, "write_temporary_archive", recording)
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/backup").status_code == 200

    assert len(written) == 1
    assert not written[0].exists()
