"""Undo of an installed restore compares each replaced preference section and setting on its
own, and keeps only the ones changed after the restore (SETTINGS.md, "Restore undo")."""

from __future__ import annotations

import json
from contextlib import ExitStack
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from tests.helpers.web_api import _enter_analysis_patches
from tests.test_web.conftest import AnalysisExecutor, analysis_client
from tests.test_web.installed_backup_fixture import isolate, restore, seed
from tests.test_web.test_backup_restore import _rewrite, setup  # noqa: F401 - fixture
from vocal_analyzer.config import load_config
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.storage.edited_transcripts import load_edited_transcript
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import backup_restore
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.preferences_patch import persist_preferences_patch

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


def test_restore_merges_only_offered_sections_at_commit(setup, monkeypatch) -> None:  # noqa: F811
    backup, installed, _ = setup

    def offer_bands_only(manifest):
        manifest["preferences"] = {
            "target_overrides": manifest["preferences"]["target_overrides"],
        }

    apply = backup_restore._apply

    def edit_while_copying(plan, store):
        apply(plan, store)
        persist_preferences_patch(display={"default_timeline_zoom": "full"})

    monkeypatch.setattr(backup_restore, "_apply", edit_while_copying)
    with TestClient(create_app(job_store=installed.store)) as client:
        result = restore(client, _rewrite(backup, offer_bands_only))
        assert result.status_code == 200
        route = "/api/v1/preferences"
        saved = client.get(route).json()
        assert saved["display"]["default_timeline_zoom"] == "full"
        assert saved["target_overrides"]["pitch"] == {"low": 170.0, "high": 260.0}
        assert client.post(UNDO_URL).status_code == 200
        undone = client.get(route).json()
        assert undone["display"]["default_timeline_zoom"] == "full"
        assert undone["target_overrides"] == BANDS_HERE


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
        manifest["preferences"]["reference_recordings"] = {
            "masculine_reference": "session1",
            "androgynous_reference": "session1",
        }
        row = next(r for r in manifest["sessions"] if r["session"]["id"] == "session1")
        row["session"]["timestamp"] = "2020-01-01T12:00:00Z"

    with TestClient(create_app(job_store=installed.store)) as client:
        local = {"masculine_reference": "session1"}
        route = "/api/v1/preferences"
        assert client.patch(route, json={"reference_recordings": local}).status_code == 200
        assert restore(client, _rewrite(backup, other_take)).status_code == 200
        assert client.get(route).json()["reference_recordings"] == local


@pytest.mark.parametrize("source", ["session1", "session2", "absent"])
def test_unrelated_retry_cannot_claim_a_recording(setup, source) -> None:  # noqa: F811
    backup, installed, _ = setup
    store = installed.store

    def pending_rerun(manifest):
        original = next(r for r in manifest["sessions"] if r["session"]["id"] == "session1")
        original["session"]["timestamp"] = store.get("session1").created_at
        retry = next(r for r in manifest["jobs"] if r["job"]["id"] == "failed2")
        retry["job"]["label"] = "Retry"
        retry["job"]["input"].update(transcript_source="edited", record_id="rec-1")
        retry["provenance"].update(rerun_of=source, input_sha256="a" * 64)
        manifest["preferences"]["reference_recordings"] = {"masculine_reference": "session1"}

    with analysis_client(store) as client, ExitStack() as stack:
        assert restore(client, _rewrite(backup, pending_rerun)).status_code == 200
        _enter_analysis_patches(stack)
        assert client.post("/api/v1/jobs/failed2/analyze").status_code == 202
        assert client.get("/api/v1/preferences").json()["reference_recordings"] == {
            "masculine_reference": "session1"
        }
    reopened = JobStore(installed.data)
    retried = reopened.get("failed2")
    assert retried is not None and retried.status == "done"
    assert not ({"rerun_of", "transcript_source", "record_id"} & retried.input.keys())
    assert load_edited_transcript(reopened, "failed2") is None
    assert reopened.resolve_audio_path("failed2", retried.audio_path).read_bytes() == b"\x04" * 300
    assert reopened.analyses_by_record() == {"rec-1": "session1", "rec-2": "session2"}


@pytest.mark.parametrize(
    "origin", ["imported", "matching", "interrupted", "different", "missing", "deleted", "changed"]
)
def test_restored_retry_replaces_only_its_verified_source(tmp_path, monkeypatch, origin) -> None:
    source = isolate(monkeypatch, tmp_path / "source")
    seed(source)
    with analysis_client(source.store, AnalysisExecutor()) as client:
        queued = client.post("/api/v1/sessions/session1/jobs", data={"transcript_source": "edited"})
        assert queued.status_code == 200
        job_id = queued.json()["job_id"]
        backup = client.get("/api/v1/backup")
        assert backup.status_code == 200

    target = isolate(monkeypatch, tmp_path / "target")
    if origin != "imported":
        seed(target)
        local = target.store.get("session1")
        path = target.store.resolve_audio_path("session1", local.audio_path)
        if origin == "different":
            path.write_bytes(b"other")
        elif origin == "missing":
            path.unlink()
        elif origin == "deleted":
            target.store.delete("session1", remember=True)

    def link(manifest):
        manifest["preferences"]["reference_recordings"] = {"masculine_reference": "session1"}
        if origin != "imported":
            manifest["sessions"][0]["session"]["timestamp"] = local.created_at

    with analysis_client(target.store) as client:
        if origin in ("matching", "interrupted"):
            target.store.delete("failed1")
            pin = {"reference_recordings": {"feminine_reference": "session1"}}
            assert client.patch("/api/v1/preferences", json=pin).status_code == 200
        assert restore(client, _rewrite(backup.content, link)).status_code == 200
    if origin == "changed":
        path.write_bytes(b"other")
    reopened = JobStore(target.data)
    with analysis_client(reopened) as client, ExitStack() as stack:
        _enter_analysis_patches(stack)
        if origin == "interrupted":
            stack.enter_context(patch.object(restore_journal, "write_journal", side_effect=OSError))
        assert client.post(f"/api/v1/jobs/{job_id}/analyze").status_code == 202
        references = client.get("/api/v1/preferences").json()["reference_recordings"]
    if origin == "interrupted":
        assert references == {"masculine_reference": "session1"}
        assert path.read_bytes() == b"\x01" * 1000
        assert load_edited_transcript(reopened, "session1") is not None
        with analysis_client(reopened) as client:
            references = client.get("/api/v1/preferences").json()["reference_recordings"]
    retried = reopened.get(job_id)
    assert retried is not None and retried.result is not None
    assert reopened.resolve_audio_path(job_id, retried.audio_path).read_bytes() == b"\x01" * 1000
    if origin in ("imported", "matching", "interrupted"):
        assert references == {"masculine_reference": job_id}
        assert reopened.analyses_by_record() == {"rec-1": job_id}
        assert reopened.get("session1") is None
        assert retried.result["transcript_status"] == {"state": "available", "source": "edited"}
        assert [w["text"] for w in retried.result["transcript"]["segments"]] == ["hi", "there"]
        with analysis_client(reopened) as client, ExitStack() as stack:
            if origin == "matching":
                _enter_analysis_patches(stack)
                again = client.post(f"/api/v1/sessions/{job_id}/jobs")
                assert again.status_code == 200
                assert reopened.get(job_id) is None
                job_id = again.json()["job_id"]
            undo = client.post(UNDO_URL)
            assert undo.status_code == 200
        after = JobStore(target.data)
        if origin == "imported":
            assert after.get(job_id) is None
        else:
            assert undo.json()["removed"]["recordings"] == 1
            assert after.get("failed1") is None
            with analysis_client(after) as client:
                refs = client.get("/api/v1/preferences").json()["reference_recordings"]
                assert refs == {"feminine_reference": job_id}
            assert after.analyses_by_record() == {"rec-1": job_id}
            assert load_edited_transcript(after, job_id) is not None
            assert after.resolve_audio_path(job_id, after.get(job_id).audio_path).read_bytes() == (
                b"\x01" * 1000
            )
    else:
        assert references == ({"masculine_reference": "session1"} if origin == "changed" else {})
        assert load_edited_transcript(reopened, job_id) is None
        assert "transcript_source" not in retried.input
        if origin == "deleted":
            assert reopened.get("session1") is None
        else:
            assert reopened.analyses_by_record() == {"rec-1": "session1"}
            assert load_edited_transcript(reopened, "session1") is not None
            if origin != "missing":
                assert path.read_bytes() == b"other"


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
