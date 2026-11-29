"""Undo of a restore in the installed app is refused once the 60 s window after the restore
has passed (SETTINGS.md, "Restore undo")."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import isolate, restore, seed
from tests.test_web.test_backup_restore import _backup_from_other_computer
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.practice_records import load_practice_records

RESTORED_AT = datetime(2026, 11, 8, 12, 0, tzinfo=UTC)


@pytest.fixture
def restored(tmp_path, monkeypatch):
    """This computer's data with a backup from another computer restored at RESTORED_AT, and
    a function that moves the clock on by a number of seconds."""
    backup = _backup_from_other_computer(tmp_path, monkeypatch)
    installed = isolate(monkeypatch, tmp_path / "here")
    seed(installed)
    clock = [RESTORED_AT]
    monkeypatch.setattr(restore_journal, "clock", lambda: clock[0])

    def advance(seconds: float) -> None:
        clock[0] = RESTORED_AT + timedelta(seconds=seconds)

    with TestClient(create_app(job_store=installed.store)) as client:
        assert restore(client, backup).status_code == 200
        yield client, installed, advance


def _listed(installed) -> list[str]:
    """The recordings and practice records here, by id."""
    jobs = [
        job_id
        for job_id in ("session1", "failed1", "session2", "failed2")
        if installed.store.get(job_id)
    ]
    return jobs + sorted(record.id for record in load_practice_records())


def test_undo_30_s_after_the_restore_removes_what_it_added(restored) -> None:
    client, installed, advance = restored
    advance(30)

    undo = client.post("/api/v1/backup/restore/undo")

    assert undo.status_code == 200
    assert undo.json()["removed"] == {
        "recordings": 2,
        "practice_records": 1,
        "speaker_references": 1,
    }
    assert _listed(installed) == ["session1", "failed1", "rec-1"]


def test_undo_61_s_after_the_restore_is_refused_and_the_restore_kept(restored) -> None:
    client, installed, advance = restored
    advance(61)

    undo = client.post("/api/v1/backup/restore/undo")

    assert undo.status_code == 409
    assert undo.json()["code"] == "restore_undo_unavailable"
    assert undo.json()["message"] == "This restore is kept and can no longer be undone."
    assert _listed(installed) == ["session1", "failed1", "session2", "failed2", "rec-1", "rec-2"]
    assert not (installed.data / "last-restore.json").exists()


def test_undo_of_a_journal_written_without_applied_at_is_refused(restored) -> None:
    """A journal from before the window was recorded counts as expired."""
    client, installed, _advance = restored
    path = installed.data / "last-restore.json"
    path.write_text(path.read_text().replace('"applied_at"', '"_unused"'))

    undo = client.post("/api/v1/backup/restore/undo")

    assert undo.status_code == 409
    assert undo.json()["code"] == "restore_undo_unavailable"
    assert _listed(installed) == ["session1", "failed1", "session2", "failed2", "rec-1", "rec-2"]
    assert not path.exists()
