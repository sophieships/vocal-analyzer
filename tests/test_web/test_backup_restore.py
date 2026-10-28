"""Backup restore, its preview and its undo in the installed app."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import (
    REPO,
    SPEAKER,
    VECTOR,
    InstalledData,
    _job_with_audio,
    isolate,
    seed,
)
from tests.test_web.installed_backup_fixture import REPORT as BASE_REPORT
from vocal_analyzer.config import persist_config_update
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.storage.enrollments import list_enrollments, save_enrollment
from vocal_analyzer.storage.jobs import Job
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, save_session_embedding
from vocal_analyzer.web import backup_api, backup_restore
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.practice_records import append_practice_record, load_practice_records
from vocal_analyzer.web.preferences import (
    DisplayPrefs,
    Preferences,
    TargetOverride,
    save_preferences,
)

BROWSER_EXPORT = REPO / "tests" / "test_web" / "browser-backup-export.ts"
NOTHING_ADDED = {
    "sessions": 0,
    "unfinished_analyses": 0,
    "practice_records": 0,
    "speaker_references": 0,
}


def _seed_other_computer(installed: InstalledData) -> None:
    """The base data plus session2 (800 bytes, rec-2, a speaker vector), failed analysis
    failed2 (300 bytes), practice record rec-2 and reference "coach", with a 170-260 Hz pitch
    band, resonance in Hz, the masculine profile and gender coding off."""
    seed(installed)
    store = installed.store
    session = Job.new(id="session2", input={"record_id": "rec-2"}, filename="evening.wav")
    _job_with_audio(
        store,
        session.with_updates(status="done", phase="done", label="Evening", result=BASE_REPORT),
        b"\x03" * 800,
    )
    save_session_embedding(
        store.session_embedding_path("session2"), SessionEmbedding(embedding=VECTOR, **SPEAKER)
    )
    failed = Job.new(id="failed2", input={}, filename="later.wav").with_updates(
        status="error", phase="error", error={"code": "analysis_failed", "message": "Too short"}
    )
    _job_with_audio(store, failed, b"\x04" * 300)
    append_practice_record(
        record_id="rec-2",
        duration_seconds=20.0,
        percent_in_target=75.0,
        timestamp="2026-10-02T10:00:00+00:00",
    )
    save_enrollment(
        name="coach",
        embedding=VECTOR,
        embedding_model_name=SPEAKER["model_name"],
        embedding_model_version=SPEAKER["model_version"],
        artifact_sha256=SPEAKER["artifact_sha256"],
        preprocessing_id=SPEAKER["preprocessing_id"],
        source_path="coach.wav",
        source_sha256="b" * 64,
        directory=installed.data / "enrollments",
        created_at="2026-10-02T09:00:00+00:00",
    )
    persist_config_update(goal_profile="masculine_reference", show_classification=False)
    save_preferences(
        Preferences(
            target_overrides={"pitch": TargetOverride(low=170.0, high=260.0)},
            display=DisplayPrefs(resonance_unit="dispersion_hz"),
        )
    )


def _backup_from_other_computer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> bytes:
    _seed_other_computer(isolate(monkeypatch, tmp_path / "other"))
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/backup")
    assert response.status_code == 200
    return response.content


def _state(root: Path) -> dict[str, object]:
    """Database rows and every other file under ``root`` (settings files included) with its
    SHA-256."""
    data = root / "data"
    with sqlite3.connect(data / "jobs.db") as conn:
        jobs = conn.execute("SELECT * FROM jobs ORDER BY id").fetchall()
    with sqlite3.connect(data / "practice.db") as conn:
        records = conn.execute("SELECT * FROM records ORDER BY record_id").fetchall()
        tombstones = conn.execute("SELECT * FROM tombstones ORDER BY record_id").fetchall()
    files = {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.name.startswith(("jobs.db", "practice.db"))
    }
    return {"jobs": jobs, "records": records, "tombstones": tombstones, "files": files}


def _restore(client: TestClient, backup: bytes, **params: str):
    return client.post(
        "/api/v1/backup/restore",
        params=params,
        files={"file": ("backup.vab", backup, "application/vnd.vocal-analyzer.backup")},
    )


def _rewrite(backup: bytes, change) -> bytes:
    """``backup`` with its manifest passed through ``change`` and its checksum renewed."""
    length = int.from_bytes(backup[8:12], "big")
    envelope = json.loads(backup[12 : 12 + length])
    manifest = json.loads(envelope["body"])
    change(manifest)
    body = json.dumps(manifest)
    out = json.dumps({"body": body, "sha256": hashlib.sha256(body.encode()).hexdigest()}).encode()
    return b"VABAK001" + len(out).to_bytes(4, "big") + out + backup[12 + length :]


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """A backup from another computer, and this computer's data under tmp_path/here."""
    backup = _backup_from_other_computer(tmp_path, monkeypatch)
    installed = isolate(monkeypatch, tmp_path / "here")
    seed(installed)
    return backup, installed, tmp_path / "here"


def test_restore_adds_what_is_missing_and_undo_puts_everything_back(setup) -> None:
    backup, installed, here = setup
    with TestClient(create_app()) as client:
        before = _state(here)
        response = _restore(client, backup)
        assert response.status_code == 200, response.json()
        assert response.json() == {
            "dry_run": False,
            "backup_version": 4,
            "added": {
                "sessions": 1,
                "unfinished_analyses": 1,
                "practice_records": 1,
                "speaker_references": 1,
            },
            "skipped": {
                "sessions": 1,
                "unfinished_analyses": 1,
                "practice_records": 1,
                "speaker_references": 1,
            },
            "replaced": [
                "preferences.target_overrides",
                "preferences.display",
                "settings.goal_profile",
                "settings.show_classification",
            ],
        }
        # The uploaded backup was staged here and is removed once the restore ends.
        assert list((here / "data" / "backup-staging").iterdir()) == []
        session = installed.store.get("session2")
        assert (session.status, session.label, session.input) == (
            "done",
            "Evening",
            {"record_id": "rec-2"},
        )
        audio = installed.store.resolve_audio_path("session2", session.audio_path)
        assert audio.read_bytes() == b"\x03" * 800
        assert installed.store.session_embedding_path("session2").is_file()
        assert client.get("/api/v1/sessions/session2").status_code == 200
        failed = installed.store.get("failed2")
        assert (failed.status, failed.error) == (
            "error",
            {"code": "analysis_failed", "message": "Too short"},
        )
        assert sorted(record.id for record in load_practice_records()) == ["rec-1", "rec-2"]
        assert [item.name for item in list_enrollments()] == ["coach", "me"]
        preferences = client.get("/api/v1/preferences").json()
        assert preferences["target_overrides"] == {"pitch": {"low": 170.0, "high": 260.0}}
        assert preferences["display"]["resonance_unit"] == "dispersion_hz"
        config = client.get("/api/v1/config").json()
        assert (config["goal_profile"], config["show_classification"]) == (
            "masculine_reference",
            False,
        )

        undo = client.post("/api/v1/backup/restore/undo")
        assert undo.status_code == 200
        assert undo.json() == {
            "removed": {"recordings": 2, "practice_records": 1, "speaker_references": 1},
            "kept": [],
        }
        assert _state(here) == before
        assert client.post("/api/v1/backup/restore/undo").json()["code"] == (
            "restore_undo_unavailable"
        )


def test_undo_keeps_a_setting_changed_after_the_restore(setup) -> None:
    backup, _, _ = setup
    with TestClient(create_app()) as client:
        before = client.get("/api/v1/preferences").json()["target_overrides"]
        assert _restore(client, backup).status_code == 200
        changed = client.put("/api/v1/config", json={"goal_profile": "androgynous_reference"})
        assert changed.status_code == 200

        undo = client.post("/api/v1/backup/restore/undo")
        assert undo.status_code == 200
        assert undo.json()["kept"] == ["config.toml"]
        # The later change stays; the preferences the restore replaced are put back.
        assert client.get("/api/v1/config").json()["goal_profile"] == "androgynous_reference"
        assert client.get("/api/v1/preferences").json()["target_overrides"] == before


def test_a_dry_run_reports_the_restore_and_changes_nothing(setup) -> None:
    backup, _, here = setup
    with TestClient(create_app()) as client:
        before = _state(here)
        response = _restore(client, backup, dry_run="true")
        assert response.status_code == 200
        assert response.json()["dry_run"] is True
        assert response.json()["added"] == {
            "sessions": 1,
            "unfinished_analyses": 1,
            "practice_records": 1,
            "speaker_references": 1,
        }
        assert _state(here) == before
        assert client.post("/api/v1/backup/restore/undo").status_code == 404


def test_a_backup_from_a_newer_version_is_refused_and_changes_nothing(setup) -> None:
    backup, _, here = setup
    with TestClient(create_app()) as client:
        before = _state(here)
        response = _restore(client, _rewrite(backup, lambda manifest: manifest.update(version=5)))
        assert response.status_code == 422
        assert response.json()["code"] == "archive_version_unsupported"
        assert response.json()["message"] == (
            "This backup was made by a newer version of Vocal Analyzer (backup format 5; this "
            "version reads formats 1 to 4). Update the app and restore it again. Nothing was "
            "changed."
        )
        assert _state(here) == before


def test_a_session_whose_report_is_missing_or_doubled_is_refused_and_changes_nothing(
    setup,
) -> None:
    backup, _, here = setup

    def audio_as_report(manifest: dict) -> None:
        manifest["sessions"][0]["resultId"] = manifest["sessions"][0]["audioId"]

    def two_reports(manifest: dict) -> None:
        manifest["sessions"][0]["session"]["result"] = BASE_REPORT

    with TestClient(create_app()) as client:
        before = _state(here)
        for change in (audio_as_report, two_reports):
            response = _restore(client, _rewrite(backup, change))
            assert response.status_code == 422
            assert response.json()["code"] == "archive_invalid"
        assert _state(here) == before


def test_a_failure_part_way_takes_the_restore_back(setup, monkeypatch) -> None:
    backup, _, here = setup

    def disk_full(prefs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backup_restore, "save_preferences", disk_full)
    with TestClient(create_app()) as client:
        before = _state(here)
        response = _restore(client, backup)
        assert response.status_code == 500
        assert response.json()["code"] == "backup_restore_failed"
        assert _state(here) == before


def test_an_upload_over_the_limit_is_refused_and_not_kept(setup, monkeypatch) -> None:
    backup, _, here = setup
    monkeypatch.setattr(backup_api, "ARCHIVE_BYTES", 1000)
    with TestClient(create_app()) as client:
        before = _state(here)
        response = _restore(client, backup)
        assert response.status_code == 413
        assert response.json()["code"] == "upload_too_large"
        assert list((here / "data" / "backup-staging").iterdir()) == []
        assert _state(here) == before


def test_a_restore_the_process_stopped_in_is_taken_back_before_the_next(setup) -> None:
    backup, installed, _ = setup
    with TestClient(create_app()) as client:
        assert _restore(client, backup).status_code == 200
        # A crash before the last journal write leaves it at "applying".
        journal = restore_journal.read_journal(installed.data)
        restore_journal.write_journal(installed.data, replace(journal, status="applying"))
        response = _restore(client, backup)
        assert response.status_code == 200
        # The stopped restore was removed first, so the same items are added again.
        assert response.json()["added"] == {
            "sessions": 1,
            "unfinished_analyses": 1,
            "practice_records": 1,
            "speaker_references": 1,
        }


def test_only_the_preference_sections_in_the_backup_are_replaced(setup) -> None:
    backup, _, _ = setup
    only_bands = _rewrite(
        backup,
        lambda manifest: manifest.update(
            preferences={"target_overrides": manifest["preferences"]["target_overrides"]}
        ),
    )
    with TestClient(create_app()) as client:
        response = _restore(client, only_bands, dry_run="true")
        assert response.json()["replaced"] == [
            "preferences.target_overrides",
            "settings.goal_profile",
            "settings.show_classification",
        ]
        assert _restore(client, only_bands).status_code == 200
        preferences = client.get("/api/v1/preferences").json()
        assert preferences["target_overrides"] == {"pitch": {"low": 170.0, "high": 260.0}}
        assert preferences["display"]["resonance_unit"] == "vtl_cm"


def test_refusing_duplicates_changes_nothing(setup) -> None:
    backup, _, here = setup
    with TestClient(create_app()) as client:
        before = _state(here)
        response = _restore(client, backup, duplicates="refuse")
        assert response.status_code == 409
        assert response.json()["code"] == "archive_duplicate"
        assert _state(here) == before


@pytest.mark.requires_node
def test_a_browser_backup_restores_into_the_installed_app(tmp_path, monkeypatch) -> None:
    if shutil.which("node") is None:
        pytest.skip("node is required to make a backup with the browser's exporter")
    backup = tmp_path / "browser.vab"
    result = subprocess.run(
        ["node", "--import", "tsx", str(BROWSER_EXPORT), str(backup)],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=REPO,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    installed = isolate(monkeypatch, tmp_path / "here")
    with TestClient(create_app()) as client:
        response = _restore(client, backup.read_bytes())
        assert response.status_code == 200
        assert response.json()["added"] == {**NOTHING_ADDED, "sessions": 1}
        session = installed.store.get("browser1")
        # The browser session had no name; it takes the recording's file name.
        assert (session.status, session.label) == ("done", "voice.wav")
        audio = installed.store.resolve_audio_path("browser1", session.audio_path)
        assert (audio.name, audio.read_bytes()) == ("audio.wav", b"recording")
        listed = client.get("/api/v1/sessions").json()
        assert [row["id"] for row in listed["items"]] == ["browser1"]
        opened = client.get("/api/v1/sessions/browser1")
        assert opened.status_code == 200
        assert opened.json()["result"]["analysis"]["pitch"]["median"] == 200


def test_a_library_whose_reports_pass_16_mib_restores_into_an_empty_data_folder(
    tmp_path, monkeypatch
) -> None:
    source = isolate(monkeypatch, tmp_path / "other")
    # 700,000 samples of "0.123456," make each report about 6.3 MB, so three pass 16 MiB.
    timeline = {**BASE_REPORT["timeline"], "waveform_samples": [0.123456] * 700_000}
    for number in (1, 2, 3):
        job = Job.new(id=f"big{number}", input={"record_id": f"rec-{number}"}, filename="a.wav")
        result = {**BASE_REPORT, "timeline": timeline}
        done = job.with_updates(status="done", phase="done", label=f"Take {number}", result=result)
        _job_with_audio(source.store, done, bytes([number]) * 100)
        append_practice_record(
            record_id=f"rec-{number}",
            duration_seconds=10.0 * number,
            percent_in_target=None,
            timestamp=f"2026-10-0{number}T10:00:00+00:00",
        )
    with TestClient(create_app()) as client:
        exported = client.get("/api/v1/backup")
    assert exported.status_code == 200, exported.content[:200]
    assert len(exported.content) > 16 * 1024**2

    installed = isolate(monkeypatch, tmp_path / "here")
    with TestClient(create_app()) as client:
        preview = _restore(client, exported.content, dry_run="true")
        assert preview.status_code == 200, preview.json()
        assert preview.json()["added"] == {**NOTHING_ADDED, "sessions": 3, "practice_records": 3}
        assert installed.store.get("big1") is None
        response = _restore(client, exported.content)
        assert response.status_code == 200, response.json()
        assert response.json()["added"] == {**NOTHING_ADDED, "sessions": 3, "practice_records": 3}
        listed = client.get("/api/v1/sessions").json()["items"]
        assert sorted((row["id"], row["label"]) for row in listed) == [
            ("big1", "Take 1"),
            ("big2", "Take 2"),
            ("big3", "Take 3"),
        ]
        for number in (1, 2, 3):
            result = client.get(f"/api/v1/sessions/big{number}").json()["result"]
            assert len(result["timeline"]["waveform_samples"]) == 700_000
            assert result["timeline"]["waveform_samples"][-1] == 0.123456
            assert result["analysis"]["pitch"]["median"] == 200
            job = installed.store.get(f"big{number}")
            audio = installed.store.resolve_audio_path(job.id, job.audio_path)
            assert audio.read_bytes() == bytes([number]) * 100
    records = sorted((r.id, r.duration_seconds) for r in load_practice_records())
    assert records == [("rec-1", 10.0), ("rec-2", 20.0), ("rec-3", 30.0)]


def test_a_version_3_backup_with_reports_in_the_manifest_still_restores(
    tmp_path, monkeypatch
) -> None:
    fixture = REPO / "tests/fixtures/storage/vab/browser-backup-substitute-v3-main-0a7b0280.vab"
    installed = isolate(monkeypatch, tmp_path / "here")
    with TestClient(create_app()) as client:
        response = _restore(client, fixture.read_bytes())
        assert response.status_code == 200, response.json()
        assert response.json()["backup_version"] == 3
        assert response.json()["added"] == {**NOTHING_ADDED, "sessions": 1}
        opened = client.get("/api/v1/sessions/browser1").json()
        assert opened["result"]["analysis"]["pitch"]["median"] == 200
    session = installed.store.get("browser1")
    audio = installed.store.resolve_audio_path("browser1", session.audio_path)
    assert audio.read_bytes() == b"recording"
