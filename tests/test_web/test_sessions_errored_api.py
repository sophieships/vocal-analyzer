"""The errored group in GET /api/v1/sessions: failed jobs listed beside the saved sessions."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from tests.helpers.web_api import _seed_job
from vocal_analyzer.storage.job_cursor import encode_cursor
from vocal_analyzer.web import analysis_runtime


def test_sessions_endpoint_surfaces_errored_jobs_separately(client):
    """Errored analyses ride in an additive `errored` array — never mixed into
    `items` — carrying the failure message and audio availability (#348)."""
    _seed_job(
        "done-1",
        status="done",
        filename="ok.wav",
        result={"analysis": {}},
        last_heartbeat=datetime(2026, 4, 2, 10, tzinfo=UTC).timestamp(),
    )
    _seed_job(
        "err-1",
        status="error",
        filename="broken.wav",
        error="Analysis failed: dispersion crash",
        last_heartbeat=datetime(2026, 4, 3, 10, tzinfo=UTC).timestamp(),
    )

    payload = client.get("/api/v1/sessions").json()

    # The done session is the only item; the errored job never pollutes it.
    assert [i["id"] for i in payload["items"]] == ["done-1"]
    assert payload["errored"] == [
        {
            "id": "err-1",
            "label": None,
            "timestamp": "2026-04-03T10:00:00+00:00",
            "filename": "broken.wav",
            "error": "Analysis failed: dispersion crash",
            "code": "job_not_complete",
            "has_audio": True,
        }
    ]


def test_sessions_errored_reports_missing_audio(client):
    """A retry needs the audio; the errored row says up front when it's gone so
    the client can offer delete-only (a retry would 404)."""
    _seed_job("err-noaudio", status="error", filename="gone.wav", error="boom")
    Path(analysis_runtime._get_job_store().get("err-noaudio").audio_path).unlink()

    errored = client.get("/api/v1/sessions").json()["errored"]
    row = next(e for e in errored if e["id"] == "err-noaudio")
    assert row["has_audio"] is False


def test_sessions_errored_tolerates_a_malformed_error_blob(client):
    """job.error comes off disk untyped; a row whose error isn't a dict (a
    hand-edited or corrupt blob) must degrade to the generic message, never
    500 the whole library listing."""
    _seed_job("err-malformed", status="error", filename="weird.wav", error="boom")
    # Simulate a hand-edited blob: replace the structured error dict with a
    # bare string directly on disk (the store itself only writes dicts).
    blob_path = analysis_runtime._get_job_store().jobs_dir / "err-malformed" / "job.json"
    blob = json.loads(blob_path.read_text())
    blob["error"] = "not-a-dict"
    blob_path.write_text(json.dumps(blob))

    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    row = next(e for e in resp.json()["errored"] if e["id"] == "err-malformed")
    assert row["error"] == "Analysis failed."
    assert row["code"] is None


def test_sessions_errored_group_only_on_the_first_page(client):
    """A paginated scroll through saved sessions must not re-list failures on
    every page — the errored group rides only the uncursored first page."""

    _seed_job("err-page", status="error", filename="x.wav", error="boom")

    first = client.get("/api/v1/sessions").json()
    assert [e["id"] for e in first["errored"]] == ["err-page"]

    paged = client.get("/api/v1/sessions?cursor=" + encode_cursor("2099-01-01", "zzz")).json()
    assert paged["errored"] == []
