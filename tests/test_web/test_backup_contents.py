"""What a backup carries: reports past the manifest's limit, older formats' reports and
sessions saved without an analysis."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import (
    NOTHING_ADDED,
    REPO,
    _job_with_audio,
    isolate,
    restore,
)
from tests.test_web.installed_backup_fixture import REPORT as BASE_REPORT
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.practice_records import append_practice_record, load_practice_records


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
    with TestClient(create_app(job_store=source.store)) as client:
        exported = client.get("/api/v1/backup")
    assert exported.status_code == 200, exported.content[:200]
    assert len(exported.content) > 16 * 1024**2

    installed = isolate(monkeypatch, tmp_path / "here")
    with TestClient(create_app(job_store=installed.store)) as client:
        preview = restore(client, exported.content, dry_run="true")
        assert preview.status_code == 200, preview.json()
        assert preview.json()["added"] == {**NOTHING_ADDED, "sessions": 3, "practice_records": 3}
        assert installed.store.get("big1") is None
        response = restore(client, exported.content)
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
    with TestClient(create_app(job_store=installed.store)) as client:
        response = restore(client, fixture.read_bytes())
        assert response.status_code == 200, response.json()
        assert response.json()["backup_version"] == 3
        assert response.json()["added"] == {**NOTHING_ADDED, "sessions": 1}
        opened = client.get("/api/v1/sessions/browser1").json()
        assert opened["result"]["analysis"]["pitch"]["median"] == 200
    session = installed.store.get("browser1")
    audio = installed.store.resolve_audio_path("browser1", session.audio_path)
    assert audio.read_bytes() == b"recording"


def test_sessions_saved_without_an_analysis_restore_as_they_were(tmp_path, monkeypatch) -> None:
    source = isolate(monkeypatch, tmp_path / "other")
    # Sessions moved from the old history file can be saved with no analysis, with or without
    # their recording.
    for job_id in ("withaudio", "noaudio"):
        job = Job.new(id=job_id, input={}, filename=f"{job_id}.wav")
        done = job.with_updates(status="done", phase="done", label=job_id)
        if job_id == "withaudio":
            _job_with_audio(source.store, done, b"\x05" * 50)
        else:
            source.store.create(done)
    with TestClient(create_app(job_store=source.store)) as client:
        exported = client.get("/api/v1/backup")
    assert exported.status_code == 200

    installed = isolate(monkeypatch, tmp_path / "here")
    with TestClient(create_app(job_store=installed.store)) as client:
        response = restore(client, exported.content)
        assert response.status_code == 200, response.json()
        assert response.json()["added"] == {**NOTHING_ADDED, "sessions": 2}
        listed = client.get("/api/v1/sessions").json()["items"]
        assert sorted((row["id"], row["has_analysis"], row["has_audio"]) for row in listed) == [
            ("noaudio", False, False),
            ("withaudio", False, True),
        ]
        assert client.get("/api/v1/sessions/noaudio").json()["result"] is None
    job = installed.store.get("withaudio")
    audio = installed.store.resolve_audio_path(job.id, job.audio_path)
    assert audio.read_bytes() == b"\x05" * 50
