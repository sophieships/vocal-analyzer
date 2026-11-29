"""The installed app's backup export restores into the browser version."""

from __future__ import annotations

import asyncio
import contextlib
import copy

import pytest
from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import REPORT, browser_import, isolate, seed
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web import backup_api
from vocal_analyzer.web.app import create_app


@pytest.mark.requires_node
@pytest.mark.live_python
def test_an_exported_backup_restores_into_the_browser_version(tmp_path, monkeypatch) -> None:
    installed = isolate(monkeypatch, tmp_path)
    seed(installed)
    with TestClient(create_app(job_store=installed.store)) as client:
        response = client.get("/api/v1/backup")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.vocal-analyzer.backup"
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="vocal-analyzer-backup-'
    )
    backup = tmp_path / "installed.vab"
    backup.write_bytes(response.content)

    browser = browser_import(backup)

    kinds = ("sessions", "unfinished_analyses", "practice_records", "speaker_references")
    assert browser["restored"] == {
        "added": dict.fromkeys(kinds, 1),
        "skipped": dict.fromkeys(kinds, 0),
        # The seed chose a goal and saved a pitch band and a resonance unit.
        "replaced": [
            "preferences.target_overrides",
            "preferences.display",
            "settings.goal_profile",
        ],
    }
    assert browser["sessions"] == [
        {
            "id": "session1",
            "label": "Morning",
            "has_audio": True,
            "has_analysis": True,
            "recordId": "rec-1",
            "audio": 1000,
            "median": 200,
            # The seeded edit of Whisper's "hello" (0.0-0.8 s), split by character count.
            "edited": [["hi", 0.0, 0.229, True], ["there", 0.229, 0.8, True]],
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


def _export_with(tmp_path, monkeypatch, job_id: str, result: dict | None) -> dict:
    """What the browser holds after importing a backup of the seeded data plus one saved entry."""
    installed = isolate(monkeypatch, tmp_path)
    seed(installed)
    installed.store.create(
        Job.new(id=job_id, input={}, filename=job_id + ".wav").with_updates(
            status="done", phase="done", label=job_id, result=result
        )
    )
    with TestClient(create_app(job_store=installed.store)) as client:
        response = client.get("/api/v1/backup")
    assert response.status_code == 200
    backup = tmp_path / "installed.vab"
    backup.write_bytes(response.content)
    return browser_import(backup)


@pytest.mark.requires_node
@pytest.mark.live_python
def test_a_result_saved_with_residual_h1_restores_into_the_browser_version(
    tmp_path, monkeypatch
) -> None:
    # Saved before 19 Sep 2026, when residual H1* could be the preferred metric.
    legacy = copy.deepcopy(REPORT)
    legacy["analysis"]["voice_quality"] = {
        "corrected_h1_h2_db": 3.1,
        "residual_h1_db": 1.3,
        "preferred_metric": "residual_h1",
    }

    browser = _export_with(tmp_path, monkeypatch, "legacy", legacy)

    assert browser["restored"]["added"]["sessions"] == 2
    assert browser["restored"]["added"]["unfinished_analyses"] == 1
    assert [(s["id"], s["median"]) for s in browser["sessions"]] == [
        ("legacy", 200),
        ("session1", 200),
    ]


@pytest.mark.requires_node
@pytest.mark.live_python
def test_an_entry_saved_without_an_analysis_restores_into_the_browser_version(
    tmp_path, monkeypatch
) -> None:
    browser = _export_with(tmp_path, monkeypatch, "unanalyzed", None)

    assert browser["restored"]["added"]["sessions"] == 2
    assert browser["restored"]["added"]["unfinished_analyses"] == 1
    assert [(s["id"], s["has_analysis"], s["median"]) for s in browser["sessions"]] == [
        ("session1", True, 200),
        ("unanalyzed", False, None),
    ]


async def _download(app, *, disconnect_after: int | None) -> list[dict]:
    """Request the backup over raw ASGI. With ``disconnect_after``, the client goes away after
    that many body messages: its next send fails and its next receive reports a disconnect."""
    sent: list[dict] = []
    gone = asyncio.Event()
    requested = False

    async def receive() -> dict:
        nonlocal requested
        if not requested:
            requested = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        bodies = sum(1 for item in sent if item["type"] == "http.response.body")
        if disconnect_after is not None and bodies >= disconnect_after:
            gone.set()
            raise OSError("the client closed the connection")
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/v1/backup",
        "raw_path": b"/api/v1/backup",
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    with contextlib.suppress(OSError):
        await app(scope, receive, send)
    return sent


def test_a_download_the_client_abandons_leaves_no_backup_file(tmp_path, monkeypatch) -> None:
    installed = isolate(monkeypatch, tmp_path)
    seed(installed)
    # Small chunks so the 1,500 bytes of recordings take several body messages.
    monkeypatch.setattr(backup_api, "_CHUNK", 100)
    staging = tmp_path / "data" / "backup-staging"
    with TestClient(create_app(job_store=installed.store)) as client:
        sent = asyncio.run(_download(client.app, disconnect_after=2))
        assert sent[0]["status"] == 200
        assert [item["type"] for item in sent] == [
            "http.response.start",
            "http.response.body",
            "http.response.body",
        ]
        assert list(staging.iterdir()) == []
        # The abandoned download released the one-at-a-time lock.
        assert client.get("/api/v1/backup").status_code == 200
    assert list(staging.iterdir()) == []


def test_a_second_export_while_one_runs_is_refused(tmp_path, monkeypatch) -> None:
    installed = isolate(monkeypatch, tmp_path)
    seed(installed)
    with TestClient(create_app(job_store=installed.store)) as client:
        assert backup_api.backup_lock.acquire(blocking=False)
        try:
            response = client.get("/api/v1/backup")
        finally:
            backup_api.backup_lock.release()
    assert response.status_code == 409
    assert response.json()["code"] == "backup_busy"


def test_an_export_removes_backup_files_an_earlier_crash_left(tmp_path, monkeypatch) -> None:
    installed = isolate(monkeypatch, tmp_path)
    seed(installed)
    staging = tmp_path / "data" / "backup-staging"
    staging.mkdir(parents=True)
    (staging / "vocal-analyzer-backup-crashed.vab").write_bytes(b"partial")
    (staging / "notes.txt").write_text("kept")
    with TestClient(create_app(job_store=installed.store)) as client:
        assert client.get("/api/v1/backup").status_code == 200
    assert sorted(path.name for path in staging.iterdir()) == ["notes.txt"]
