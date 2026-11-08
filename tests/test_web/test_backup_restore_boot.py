"""A restore the process stopped in the middle of is rolled back when the server starts,
before it answers a request (SETTINGS.md, "Restore undo"). In a new file because
test_backup_restore.py is close to the commit hook's size cap."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import InstalledData, isolate, restore, seed
from tests.test_web.test_backup_restore import _backup_from_other_computer
from vocal_analyzer.config import load_config
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.storage.atomic import try_lock_root
from vocal_analyzer.storage.enrollments import list_enrollments
from vocal_analyzer.storage.restore_journal import RestoreJournal
from vocal_analyzer.web import app as web_app
from vocal_analyzer.web import backup_restore
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.practice_records import load_practice_records
from vocal_analyzer.web.preferences import load_preferences, preferences_from_dict, save_preferences


@pytest.fixture
def here(tmp_path, monkeypatch) -> InstalledData:
    installed = isolate(monkeypatch, tmp_path / "here")
    seed(installed)
    return installed


def _stopped_journal(installed: InstalledData) -> None:
    """An ``applying`` journal that added session1, failed1 and never-created, and replaced
    the display section (resonance in cm before, dispersion in Hz after), with
    preferences.json holding the after value, as a process killed after its last write
    leaves it."""
    before = load_preferences().to_dict()
    after = {**before, "display": {**before["display"], "resonance_unit": "dispersion_hz"}}
    config = asdict(load_config())
    journal = RestoreJournal(
        status="applying",
        created_at="2026-11-08T12:00:00+00:00",
        jobs=("session1", "failed1", "never-created"),
        practice_records=(),
        references=(),
        replaced=("preferences.display",),
        preferences_before=before,
        preferences_after=after,
        config_stored=True,
        config_before=config,
        config_after=config,
    )
    restore_journal.write_journal(installed.data, journal)
    save_preferences(preferences_from_dict(after))


def _journal_exists(installed: InstalledData) -> bool:
    return (installed.data / restore_journal.JOURNAL_NAME).exists()


def test_a_stopped_restore_is_rolled_back_when_the_server_starts(here) -> None:
    _stopped_journal(here)

    with TestClient(create_app()) as client:
        assert client.get("/api/v1/sessions/session1").status_code == 404

    assert here.store.get("session1") is None
    assert here.store.get("failed1") is None
    assert load_preferences().display.resonance_unit == "vtl_cm"
    assert not _journal_exists(here)


def test_a_section_changed_after_the_journal_was_written_is_kept_and_logged(here, caplog) -> None:
    _stopped_journal(here)
    changed = load_preferences().to_dict()
    changed["display"] = {**changed["display"], "default_timeline_zoom": "full"}
    save_preferences(preferences_from_dict(changed))

    with caplog.at_level(logging.WARNING), TestClient(create_app()):
        pass

    display = load_preferences().display
    assert (display.resonance_unit, display.default_timeline_zoom) == ("dispersion_hz", "full")
    assert here.store.get("session1") is None
    assert "preferences.display" in caplog.text
    assert not _journal_exists(here)


def test_starting_twice_gives_the_same_end_state(here) -> None:
    _stopped_journal(here)
    with TestClient(create_app()):
        pass
    first = (load_preferences().to_dict(), here.store.get("session1"), _journal_exists(here))

    with TestClient(create_app()):
        pass

    assert (load_preferences().to_dict(), here.store.get("session1"), _journal_exists(here)) == (
        first
    )
    assert first[1:] == (None, False)


def test_a_restore_stopped_between_preferences_and_settings_is_rolled_back_at_start(
    tmp_path, monkeypatch
) -> None:
    """A real restore that adds session2, failed2, rec-2 and "coach" and replaces the pitch
    band, the display section and the goal; the process dies writing config.toml, after
    preferences.json was written."""
    backup = _backup_from_other_computer(tmp_path, monkeypatch)
    installed = isolate(monkeypatch, tmp_path / "here")
    seed(installed)

    def killed(config):
        raise OSError(5, "Input/output error")

    with monkeypatch.context() as patch, TestClient(create_app()) as client:
        patch.setattr(backup_restore, "save_config", killed)
        # The process ends instead of taking the restore back.
        patch.setattr(backup_restore, "undo_journal", lambda journal, store: None)
        assert restore(client, backup).status_code == 500
    assert installed.store.get("session2") is not None
    assert load_preferences().display.resonance_unit == "dispersion_hz"

    with TestClient(create_app()) as client:
        listed = {item["id"] for item in client.get("/api/v1/sessions").json()["items"]}

    assert listed == {"session1"}
    assert installed.store.get("session2") is None
    assert installed.store.get("failed2") is None
    assert [record.id for record in load_practice_records()] == ["rec-1"]
    assert [item.name for item in list_enrollments()] == ["me"]
    preferences = load_preferences()
    assert preferences.display.resonance_unit == "vtl_cm"
    assert (
        preferences.target_overrides["pitch"].low,
        preferences.target_overrides["pitch"].high,
    ) == (
        165.0,
        255.0,
    )
    assert load_config().goal_profile == "feminine_reference"
    assert not _journal_exists(installed)


def test_the_rollback_runs_before_the_goal_settles_and_jobs_are_reconciled(
    here, monkeypatch
) -> None:
    _stopped_journal(here)
    seen: list[tuple[str, bool]] = []
    for name in ("settle_goal_profile", "reconcile_abandoned_jobs"):

        def record(name=name) -> None:
            seen.append((name, here.store.get("session1") is not None))

        monkeypatch.setattr(web_app, name, record)

    with TestClient(create_app()):
        pass

    assert seen == [("settle_goal_profile", False), ("reconcile_abandoned_jobs", False)]


def test_no_rollback_while_an_index_rebuild_holds_the_data_folder(here) -> None:
    _stopped_journal(here)
    rebuild = try_lock_root(here.data, shared=False)
    assert rebuild is not None

    with (
        rebuild,
        pytest.raises(RuntimeError, match="An index rebuild is running on"),
        TestClient(create_app()),
    ):
        pass

    assert here.store.get("session1") is not None
    assert _journal_exists(here)


def test_an_applied_journal_past_its_undo_window_is_removed_and_its_items_kept(
    here, monkeypatch
) -> None:
    config = asdict(load_config())
    prefs = load_preferences().to_dict()
    journal = RestoreJournal(
        status="applied",
        created_at="2026-11-08T12:00:00+00:00",
        applied_at="2026-11-08T12:00:01+00:00",
        jobs=("session1",),
        practice_records=("rec-1",),
        references=(),
        replaced=(),
        preferences_before=prefs,
        preferences_after=prefs,
        config_stored=True,
        config_before=config,
        config_after=config,
    )
    restore_journal.write_journal(here.data, journal)
    monkeypatch.setattr(
        restore_journal, "clock", lambda: datetime(2026, 11, 8, 12, 2, 2, tzinfo=UTC)
    )

    with TestClient(create_app()):
        pass

    assert not _journal_exists(here)
    assert here.store.get("session1") is not None
    assert [record.id for record in load_practice_records()] == ["rec-1"]


def test_a_journal_this_build_cannot_read_is_left_and_the_server_starts(here, caplog) -> None:
    newer = {"version": 3, "status": "applying", "created_at": "2026-11-08T12:00:00+00:00"}
    newer |= {"jobs": ["session1"], "practice_records": [], "references": []}
    (here.data / restore_journal.JOURNAL_NAME).write_text(json.dumps(newer))

    with caplog.at_level(logging.ERROR), TestClient(create_app()) as client:
        assert client.get("/api/v1/sessions/session1").status_code == 200

    assert here.store.get("session1") is not None
    assert _journal_exists(here)
    assert restore_journal.JOURNAL_NAME in caplog.text
