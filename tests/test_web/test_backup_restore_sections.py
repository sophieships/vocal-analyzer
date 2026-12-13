"""Undo of an installed restore compares each replaced preference section and setting on its
own, and keeps only the ones changed after the restore (SETTINGS.md, "Restore undo")."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import restore
from tests.test_web.test_backup_restore import _rewrite, setup  # noqa: F401 - fixture
from vocal_analyzer.config import load_config
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.web import backup_restore
from vocal_analyzer.web.app import create_app

# This computer's preference sections before any restore (installed_backup_fixture.seed).
BANDS_HERE = {"pitch": {"low": 165.0, "high": 255.0}}
UNDO_URL = "/api/v1/backup/restore/undo"


def _only_analysis_settings(manifest: dict) -> None:
    """The backup carries no preferences and, of its settings, only a 120-400 Hz pitch range,
    whole-recording formants and sibilant analysis off."""
    manifest["preferences"] = {}
    for item in manifest["settings"]:
        if item["key"] == "app-config":
            item["value"] = {
                "analysis_settings": {
                    "pitch_floor": 120.0,
                    "pitch_ceiling": 400.0,
                    "formant_mode": "whole",
                    "sibilant_method": "off",
                }
            }


def test_restore_only_links_saved_recordings_and_undo_clears_the_imported_link(setup) -> None:  # noqa: F811
    backup, installed, _ = setup

    def add_links(manifest):
        manifest["preferences"]["reference_recordings"] = {
            "androgynous_reference": "session2",
            "masculine_reference": "missing",
        }

    with TestClient(create_app(job_store=installed.store)) as client:
        assert restore(client, _rewrite(backup, add_links)).status_code == 200
        route = "/api/v1/preferences"
        assert client.get(route).json()["reference_recordings"] == {
            "androgynous_reference": "session2"
        }
        assert client.post(UNDO_URL).status_code == 200
        assert client.get(route).json()["reference_recordings"] == {}


def test_undo_keeps_one_preference_section_changed_after_the_restore(setup) -> None:  # noqa: F811
    backup, installed, _ = setup
    with TestClient(create_app(job_store=installed.store)) as client:
        restored = restore(client, backup).json()
        assert restored["replaced"][:2] == ["preferences.target_overrides", "preferences.display"]
        changed = client.patch(
            "/api/v1/preferences", json={"display": {"default_timeline_zoom": "full"}}
        )
        assert changed.status_code == 200

        undo = client.post(UNDO_URL)

        assert undo.status_code == 200
        assert undo.json()["kept"] == ["preferences.display"]
        preferences = client.get("/api/v1/preferences").json()
        assert preferences["target_overrides"] == BANDS_HERE
        assert preferences["display"] == {
            "resonance_unit": "dispersion_hz",
            "default_timeline_zoom": "full",
        }
        assert client.get("/api/v1/config").json()["goal_profile"] == "feminine_reference"


def test_a_backup_reference_must_identify_the_same_local_take(setup) -> None:  # noqa: F811
    backup, installed, _ = setup

    def other_take(manifest):
        manifest["preferences"]["reference_recordings"] = {"masculine_reference": "session1"}
        row = next(r for r in manifest["sessions"] if r["session"]["id"] == "session1")
        row["session"]["timestamp"] = "2020-01-01T12:00:00Z"

    with TestClient(create_app(job_store=installed.store)) as client:
        assert restore(client, _rewrite(backup, other_take)).status_code == 200
        assert client.get("/api/v1/preferences").json()["reference_recordings"] == {}


def test_undo_keeps_one_setting_changed_after_the_restore(setup) -> None:  # noqa: F811
    backup, installed, _ = setup
    with TestClient(create_app(job_store=installed.store)) as client:
        restored = restore(client, _rewrite(backup, _only_analysis_settings)).json()
        assert restored["replaced"] == [
            "settings.pitch_range",
            "settings.formant_mode",
            "settings.sibilant_method",
        ]
        changed = client.put("/api/v1/config", json={"sibilant_method": "word_gated"})
        assert changed.status_code == 200

        undo = client.post(UNDO_URL)

        assert undo.status_code == 200
        assert undo.json()["kept"] == ["settings.sibilant_method"]
        analysis = client.get("/api/v1/config").json()["analysis_settings"]
        assert (
            analysis["pitch_floor"],
            analysis["pitch_ceiling"],
            analysis["formant_mode"],
            analysis["sibilant_method"],
        ) == (75.0, 600.0, "both", "word_gated")


def test_undo_of_a_restore_stopped_before_its_first_write_keeps_a_later_change(
    setup,  # noqa: F811
    monkeypatch,
) -> None:
    """The process stops right after the ``applying`` journal is written, and a section is
    changed before the undo."""
    backup, installed, _ = setup

    def stopped(plan, store):
        raise OSError(5, "Input/output error")

    with TestClient(create_app(job_store=installed.store)) as client:
        with monkeypatch.context() as patch:
            patch.setattr(backup_restore, "_apply", stopped)
            # The process ends instead of taking the restore back.
            patch.setattr(backup_restore, "undo_journal", lambda journal, store: None)
            assert restore(client, backup).status_code == 500
        changed = client.patch(
            "/api/v1/preferences", json={"display": {"default_timeline_zoom": "full"}}
        )
        assert changed.status_code == 200

        undo = client.post(UNDO_URL)

        assert undo.status_code == 200
        assert undo.json() == {
            "removed": {"recordings": 0, "practice_records": 0, "speaker_references": 0},
            "kept": ["preferences.display"],
        }
        preferences = client.get("/api/v1/preferences").json()
        assert preferences["target_overrides"] == BANDS_HERE
        assert preferences["display"] == {
            "resonance_unit": "vtl_cm",
            "default_timeline_zoom": "full",
        }
        assert client.get("/api/v1/config").json()["goal_profile"] == "feminine_reference"


def test_undo_removes_a_config_file_the_restore_created(setup) -> None:  # noqa: F811
    backup, installed, _ = setup
    with TestClient(create_app(job_store=installed.store)) as client:
        (installed.config / "config.toml").unlink()
        assert restore(client, backup).status_code == 200
        assert (installed.config / "config.toml").is_file()

        assert client.post(UNDO_URL).json()["kept"] == []

        assert not (installed.config / "config.toml").exists()


def test_a_stopped_restore_journal_from_an_older_build_puts_the_files_back_whole(
    setup,  # noqa: F811
) -> None:
    """The import step for a journal holding each settings file's text, which runs when
    the server starts."""
    _, installed, _ = setup
    prefs, config = installed.config / "preferences.json", installed.config / "config.toml"
    old = {
        "status": "applying",
        "created_at": "2026-11-08T12:00:00+00:00",
        "applied_at": None,
        "jobs": [],
        "practice_records": [],
        "references": [],
        "files": [
            {"path": str(prefs), "text": '{"schema_version": 2}\n', "after": None},
            {"path": str(config), "text": None, "after": None},
        ],
    }
    (installed.data / restore_journal.JOURNAL_NAME).write_text(json.dumps(old))
    with TestClient(create_app(job_store=installed.store)):
        assert prefs.read_text() == '{"schema_version": 2}\n'
        # The rollback removed the chosen config; startup then settled the saved sessions'
        # unchosen goal into a new one.
        assert load_config(config).goal_profile_origin == "legacy_default"
        assert not (installed.data / restore_journal.JOURNAL_NAME).exists()


def test_an_applied_journal_from_an_older_build_is_removed_when_the_server_starts(
    setup,  # noqa: F811
) -> None:
    _, installed, _ = setup
    journal = installed.data / restore_journal.JOURNAL_NAME
    old = {
        "status": "applied",
        "created_at": "2026-11-08T12:00:00+00:00",
        "applied_at": restore_journal.clock().isoformat(),
        "jobs": ["session1"],
        "practice_records": [],
        "references": [],
        "files": [],
    }
    journal.write_text(json.dumps(old))
    with TestClient(create_app(job_store=installed.store)) as client:
        undo = client.post(UNDO_URL)

        assert undo.status_code == 404
        assert installed.store.get("session1") is not None
        assert not journal.exists()
