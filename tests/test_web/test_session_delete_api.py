"""DELETE /api/v1/sessions/{session_id}."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from tests.helpers.web_api import (
    _corrupt_job_result,
    _seed_job,
    _session_items,
    _upload_with_analysis,
)
from vocal_analyzer.web import analysis_runtime


def test_delete_session_removes_record_and_files(client, tmp_path):
    """DELETE /api/v1/sessions/{id} should remove the session record and files."""
    _upload_with_analysis(client)

    sessions = _session_items(client)
    assert len(sessions) == 1
    session_id = sessions[0]["id"]
    session_dir = analysis_runtime._get_job_store().jobs_dir / session_id
    assert session_dir.exists()

    resp = client.delete(f"/api/v1/sessions/{session_id}")
    assert resp.status_code == 204

    assert _session_items(client) == []
    assert not session_dir.exists()


def test_delete_session_not_found(client):
    resp = client.delete("/api/v1/sessions/nonexistent-id-12345")
    assert resp.status_code == 404


def test_delete_session_wraps_corrupt_result(client):
    _seed_job("session-1", status="done", result={"analysis": {}})
    _corrupt_job_result("session-1")

    resp = client.delete("/api/v1/sessions/session-1")

    assert resp.status_code == 500
    assert resp.json()["code"] == "session_read_failed"


def test_delete_session_retains_row_when_the_database_write_fails(
    client,
    monkeypatch,
):
    """A row-delete failure retains the session fully intact for retry."""
    _upload_with_analysis(client)
    sessions = _session_items(client)
    assert len(sessions) == 1
    session_id = sessions[0]["id"]

    store = analysis_runtime._get_job_store()

    def failing_delete(job_id: str, *, remember: bool = False) -> bool:
        raise sqlite3.OperationalError("simulated locked database")

    monkeypatch.setattr(store, "delete", failing_delete)

    resp = client.delete(f"/api/v1/sessions/{session_id}")
    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "session_delete_failed"
    assert body["message"] == (
        "Session could not be deleted because the session index is "
        "temporarily unavailable; the session was retained so you can retry."
    )
    assert [item["id"] for item in _session_items(client)] == [session_id]


def test_delete_session_accepts_a_held_take(client):
    """Discard deletes the held job and its WAV — a held job has no worker
    touching it, so the delete cannot race an in-flight analysis."""
    _seed_job("held-3", status="held")
    audio = Path(analysis_runtime._get_job_store().get("held-3").audio_path)
    assert audio.exists()

    resp = client.delete("/api/v1/sessions/held-3")

    assert resp.status_code == 204
    assert analysis_runtime._get_job_store().get("held-3") is None
    assert not audio.exists()


def test_delete_session_accepts_an_errored_job(client):
    """An errored analysis is deletable so its directory (and any audio) can be
    reclaimed — before #342 an errored job had no delete path and leaked forever."""
    _seed_job("err-1", status="error", error="Analysis failed: boom")
    audio = Path(analysis_runtime._get_job_store().get("err-1").audio_path)
    assert audio.exists()

    resp = client.delete("/api/v1/sessions/err-1")

    assert resp.status_code == 204
    assert analysis_runtime._get_job_store().get("err-1") is None
    assert not audio.exists()


def test_delete_session_still_rejects_in_flight_jobs(client):
    """Queued/analyzing jobs stay undeletable — a worker may be writing."""
    for job_id, status in (("q-2", "queued"), ("a-2", "analyzing")):
        _seed_job(job_id, status=status)

        resp = client.delete(f"/api/v1/sessions/{job_id}")

        assert resp.status_code == 404, status
        assert analysis_runtime._get_job_store().get(job_id) is not None


def test_delete_session_fails_and_retains_the_take_when_the_intent_marker_cannot_be_written(
    client,
    monkeypatch,
):
    """Without its marker a delete could strand audio no sweep reclaims, so
    the endpoint fails with the job, its audio and its row in place (#1005)."""
    _seed_job("held-1", status="held")
    job_dir = analysis_runtime._get_job_store().jobs_dir / "held-1"
    real_touch = Path.touch

    def touch(self, *args, **kwargs):
        if self.name == ".delete-intent":
            raise OSError(28, "No space left on device")
        real_touch(self, *args, **kwargs)

    monkeypatch.setattr(Path, "touch", touch)

    resp = client.delete("/api/v1/sessions/held-1")

    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "session_delete_failed"
    assert body["message"] == (
        "Session could not be deleted because its delete-intent marker could "
        "not be written; the session was retained so you can retry."
    )
    assert (job_dir / "audio.wav").read_bytes() == b"RIFF"
    assert sorted(p.name for p in job_dir.parent.iterdir()) == ["held-1"]
    assert analysis_runtime._get_job_store().get("held-1").status == "held"
