"""Which recording a restored, unfinished re-analysis belongs to.

A re-analysis that finishes replaces its source, so a restore may keep the link only when the
source is the same recording: same id, same date and same audio.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_web.installed_backup_fixture import REPORT, _job_with_audio, isolate, restore
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.app import create_app

TAKEN = "2026-10-01T10:00:00+00:00"
REQUESTED = "2026-10-03T09:00:00+00:00"
AUDIO, OTHER_AUDIO = b"\x01" * 1000, b"\x05" * 1000


def _save_source(store: JobStore, audio: bytes, taken: str = TAKEN) -> None:
    source = Job.new(id="source", input={}, filename="take.wav").with_updates(
        status="done", phase="done", label="Morning", result=REPORT, created_at=taken
    )
    _job_with_audio(store, source, audio)


def _backup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rerun_audio: bytes) -> bytes:
    """A backup of recording "source" and its failed re-analysis "rerun"."""
    store = isolate(monkeypatch, tmp_path / "other").store
    _save_source(store, AUDIO)
    rerun = Job.new(
        id="rerun",
        input={
            "rerun_of": "source",
            "rerun_sha256": hashlib.sha256(AUDIO).hexdigest(),
            "rerun_state": "pending",
            "requested_at": REQUESTED,
        },
        filename="take.wav",
    ).with_updates(
        status="error",
        phase="error",
        error={"code": "analysis_failed", "message": "No"},
        created_at=TAKEN,
    )
    _job_with_audio(store, rerun, rerun_audio)
    with TestClient(create_app(job_store=store)) as client:
        return client.get("/api/v1/backup").content


def _restored_rerun(store: JobStore, backup: bytes) -> Job:
    with TestClient(create_app(job_store=store)) as client:
        response = restore(client, backup)
        assert response.status_code == 200, response.text
        assert response.json()["added"]["unfinished_analyses"] == 1
    job = store.get("rerun")
    assert job is not None
    return job


def test_a_rerun_keeps_its_source_and_request_time_when_the_same_recording_is_here(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = _backup(tmp_path, monkeypatch, AUDIO)
    here = isolate(monkeypatch, tmp_path / "here").store
    _save_source(here, AUDIO)

    rerun = _restored_rerun(here, backup)

    assert (rerun.input["rerun_of"], rerun.input["requested_at"]) == ("source", REQUESTED)


@pytest.mark.parametrize(
    ("audio", "taken"),
    [
        pytest.param(OTHER_AUDIO, TAKEN, id="other-audio"),
        pytest.param(AUDIO, "2026-10-02T10:00:00+00:00", id="other-date"),
    ],
)
def test_a_rerun_does_not_attach_to_a_different_recording_with_the_same_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audio: bytes, taken: str
) -> None:
    backup = _backup(tmp_path, monkeypatch, AUDIO)
    here = isolate(monkeypatch, tmp_path / "here").store
    _save_source(here, audio, taken)

    assert "rerun_of" not in _restored_rerun(here, backup).input


def test_a_rerun_of_other_audio_than_its_source_is_restored_on_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = _backup(tmp_path, monkeypatch, OTHER_AUDIO)
    here = isolate(monkeypatch, tmp_path / "here").store

    rerun = _restored_rerun(here, backup)

    assert here.get("source") is not None
    assert "rerun_of" not in rerun.input
