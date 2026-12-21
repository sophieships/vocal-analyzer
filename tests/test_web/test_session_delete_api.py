"""DELETE /api/v1/sessions/{session_id}."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from tests.helpers.web_api import (
    _corrupt_job_result,
    _seed_job,
    _session_items,
    _upload_with_analysis,
)
from vocal_analyzer.storage import deleted_jobs
from vocal_analyzer.web import analysis_runtime, sessions_api
from vocal_analyzer.web.app import create_app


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


def test_slow_session_lookup_does_not_block_health(client, analysis_store, monkeypatch):
    _seed_job("held", status="held")
    entered, release, released = (threading.Event() for _ in range(3))
    load = sessions_api.job_records.load_job_record

    def slow_load(*args, **kwargs):
        entered.set()
        release.wait(timeout=3)
        released.set()
        return load(*args, **kwargs)

    async def exercise():
        async with AsyncClient(
            transport=ASGITransport(app=client.app), base_url=client.base_url
        ) as http:
            pending = asyncio.create_task(http.delete("/api/v1/sessions/held"))
            try:
                assert await asyncio.to_thread(entered.wait, 1)
                health = await asyncio.wait_for(http.get("/api/v1/health"), timeout=0.5)
                assert health.json()["status"] == "ok"
                assert not released.is_set()
                assert not pending.done()
            finally:
                release.set()
                response = await pending
            assert response.status_code == 204

    monkeypatch.setattr(sessions_api.job_records, "load_job_record", slow_load)
    asyncio.run(exercise())
    assert analysis_store.get("held") is None


def test_deleting_a_reference_clears_every_link_to_it_across_goals(client):
    for session in ("one", "two"):
        _seed_job(session, status="done")
    route = "/api/v1/preferences"
    first = {"feminine_reference": "one", "androgynous_reference": "one"}
    assert client.patch(route, json={"reference_recordings": first}).status_code == 200
    replacement = {"feminine_reference": "two", "custom_tracking_only": "one"}
    changed = client.patch(route, json={"reference_recordings": replacement})
    assert changed.json()["reference_recordings"] == {
        "androgynous_reference": "one",
        "custom_tracking_only": "one",
        "feminine_reference": "two",
    }
    assert client.delete("/api/v1/sessions/one").status_code == 204
    assert client.get(route).json()["reference_recordings"] == {"feminine_reference": "two"}
    client.patch(route, json={"reference_recordings": {"feminine_reference": None}})
    assert client.get(route).json()["reference_recordings"] == {}


def test_startup_retries_a_failed_reference_clear_only_for_confirmed_deletes(client):
    store = analysis_runtime._get_job_store()
    route = "/api/v1/preferences"
    links = {
        "custom_tracking_only": "deleted",
        "feminine_reference": "kept",
        "androgynous_reference": "missing",
    }
    for session in links.values():
        _seed_job(session, status="done")
    assert client.patch(route, json={"reference_recordings": links}).status_code == 200
    store.delete("missing", remember=False)
    with patch("vocal_analyzer.web.preferences_patch.save_preferences", side_effect=OSError):
        assert client.delete("/api/v1/sessions/deleted").status_code == 204

    assert store.get("deleted") is None
    assert client.get(route).json()["reference_recordings"] == links
    with TestClient(create_app(job_store=store)) as restarted:
        assert restarted.get(route).json()["reference_recordings"] == {
            "feminine_reference": "kept",
            "androgynous_reference": "missing",
        }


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
    link = {"feminine_reference": session_id}
    client.patch("/api/v1/preferences", json={"reference_recordings": link})

    store = analysis_runtime._get_job_store()

    def failing_delete(job_id: str, status: str, *, by_user: bool = False) -> bool:
        raise sqlite3.OperationalError("simulated locked database")

    monkeypatch.setattr(store, "delete_if_status", failing_delete)

    resp = client.delete(f"/api/v1/sessions/{session_id}")
    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "session_delete_failed"
    assert body["message"] == (
        "Session could not be deleted because the session index is "
        "temporarily unavailable; the session was retained so you can retry."
    )
    assert [item["id"] for item in _session_items(client)] == [session_id]
    assert client.get("/api/v1/preferences").json()["reference_recordings"] == link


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
    reclaimed — an errored job once had no delete path and leaked forever."""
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
    the endpoint fails with the job, its audio and its row in place."""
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


def _remembered_deletes() -> list[str]:
    store = analysis_runtime._get_job_store()
    return sorted(job_id for job_id, _at in deleted_jobs.read_rows(store.db_path))


def _after_the_route_reads_the_job(monkeypatch, step: Callable[[], object]) -> None:
    """Run ``step`` between the route's job read and its delete: a Save or
    retry from another tab landing in that window."""
    real_load = sessions_api.job_records.load_job_record

    def load_then_step(*args, **kwargs):
        job = real_load(*args, **kwargs)
        step()
        return job

    monkeypatch.setattr(sessions_api.job_records, "load_job_record", load_then_step)


@pytest.mark.parametrize(
    ("job_id", "status", "code"),
    [("take-1", "held", "job_not_held"), ("err-2", "error", "job_not_complete")],
)
def test_discard_keeps_a_take_that_a_save_or_retry_queued_first(
    client, monkeypatch, job_id, status, code
):
    """A Save (held) or retry (error) that queues the job between Discard's
    read and its delete wins: the queued job, its audio and its restore
    eligibility all survive, and Discard answers 409."""
    _seed_job(job_id, status=status, error="boom" if status == "error" else None)
    store = analysis_runtime._get_job_store()
    audio = Path(store.get(job_id).audio_path)
    _after_the_route_reads_the_job(
        monkeypatch,
        lambda: store.advance(job_id, expect=(status, 0), to="queued", bump_attempt=True),
    )

    resp = client.delete(f"/api/v1/sessions/{job_id}")

    assert resp.status_code == 409
    body = resp.json()
    assert body["code"] == code
    assert body["details"] == {"status": "queued"}
    assert store.get(job_id).status == "queued"
    assert audio.exists()
    assert _remembered_deletes() == []


def test_discard_answers_not_found_when_the_take_vanished_first(client, monkeypatch):
    """A sweep or another tab's Discard removing the take in the same window
    leaves nothing to delete: the reply matches a missing session."""
    _seed_job("take-2", status="held")
    store = analysis_runtime._get_job_store()
    _after_the_route_reads_the_job(monkeypatch, lambda: store.delete("take-2"))

    resp = client.delete("/api/v1/sessions/take-2")

    assert resp.status_code == 404
    assert resp.json()["code"] == "session_not_found"


def test_discarding_a_held_take_remembers_the_delete(client):
    _seed_job("take-3", status="held")

    resp = client.delete("/api/v1/sessions/take-3")

    assert resp.status_code == 204
    assert analysis_runtime._get_job_store().get("take-3") is None
    assert _remembered_deletes() == ["take-3"]
