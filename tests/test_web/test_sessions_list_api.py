"""GET /api/v1/sessions: the saved-session listing."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from tests.helpers.web_api import _corrupt_job_result, _seed_job
from vocal_analyzer.web import analysis_runtime


def test_sessions_endpoint(client):
    """Sessions endpoint should return completed labeled analysis jobs."""
    _seed_job(
        "session-1",
        status="done",
        filename="voice.wav",
        result={"analysis": {"pitch": {}}},
        last_heartbeat=datetime(2026, 4, 2, 10, tzinfo=UTC).timestamp(),
    )
    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["items"] == [
        {
            "id": "session-1",
            "label": "voice.wav",
            "timestamp": "2026-04-02T10:00:00+00:00",
            "filename": "voice.wav",
            "duration_seconds": None,
            "headlines": {},
            "has_audio": True,
            "has_analysis": True,
            "method_versions": {"f0": "1", "formant_dispersion": "1", "pitch_expressiveness": "1"},
        }
    ]
    # The current target bands accompany the list for the Progress trend.
    assert set(payload["targets"]) == {"pitch", "resonance", "expressiveness"}


def test_sessions_report_missing_audio_sidecar(client):
    """has_audio flips off when the persisted audio file is gone.

    Sessions saved before audio persistence (or whose sidecar was pruned)
    must say so up front, so the client can disable the transport instead
    of rendering a dead-looking player (UX review F2/N4).
    """
    _seed_job("session-noaudio", status="done", filename="old.wav", result={})
    job = analysis_runtime._get_job_store().get("session-noaudio")
    Path(job.audio_path).unlink()

    item = next(
        i for i in client.get("/api/v1/sessions").json()["items"] if i["id"] == "session-noaudio"
    )
    assert item["has_audio"] is False

    detail = client.get("/api/v1/sessions/session-noaudio").json()
    assert detail["has_audio"] is False


def test_sessions_endpoint_extracts_headline_metrics(client):
    """Per-session headline values come from the stored metric payloads."""
    result = {
        "metrics": [
            {"key": "f0", "value": 138.0},
            {"key": "formant_dispersion", "value": 1142.0},
            {"key": "pitch_expressiveness", "value": 3.1},
            {"key": "duration_seconds", "value": 329.0},
            {"key": "hnr_db", "value": 20.0},  # not a headline metric
        ]
    }
    _seed_job("s-head", status="done", filename="h.wav", result=result)

    item = next(i for i in client.get("/api/v1/sessions").json()["items"] if i["id"] == "s-head")
    assert item["headlines"] == {
        "f0": 138.0,
        "formant_dispersion": 1142.0,
        "pitch_expressiveness": 3.1,
    }
    assert item["duration_seconds"] == 329.0


def test_sessions_endpoint_excludes_unlabeled_jobs(client):
    """Only completed saved jobs appear in the session view."""
    _seed_job("saved", status="done", filename="saved.wav", result={"ok": True})
    job = analysis_runtime._get_job_store().get("saved")
    assert job is not None
    analysis_runtime._get_job_store().update("saved", label=None)
    _seed_job("web-session", status="done", filename="web.wav", result={"ok": True})
    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    data = resp.json()["items"]
    assert len(data) == 1
    assert data[0]["id"] == "web-session"


def test_sessions_endpoint_includes_methods_with_denormalized_headlines(client):
    """The listing serves cached headlines and each headline's resolved method version."""
    _seed_job(
        "session-1",
        status="done",
        filename="voice.wav",
        result={
            "analysis": {
                "pitch": {"median": 187.5},
                "analysis_method_version": {"formants.formant_dispersion_hz": "2"},
            },
            "metrics": [
                {"key": "f0", "value": 187.5},
                {"key": "formant_dispersion", "value": 1180.0},
                {"key": "pitch_expressiveness", "value": 4.25},
                {"key": "duration_seconds", "value": 12.5},
            ],
        },
    )

    data = client.get("/api/v1/sessions").json()["items"]

    assert len(data) == 1
    item = data[0]
    assert set(item) == {
        "id",
        "label",
        "timestamp",
        "filename",
        "duration_seconds",
        "headlines",
        "has_audio",
        "has_analysis",
        "method_versions",
    }
    assert item["id"] == "session-1"
    assert item["label"] == "voice.wav"
    assert item["filename"] == "voice.wav"
    assert item["duration_seconds"] == 12.5
    assert item["headlines"] == {
        "f0": 187.5,
        "formant_dispersion": 1180.0,
        "pitch_expressiveness": 4.25,
    }
    assert item["has_audio"] is True
    assert item["method_versions"] == {
        "f0": "1",
        "formant_dispersion": "2",
        "pitch_expressiveness": "1",
    }


def test_sessions_endpoint_handles_bad_cursor(client):
    """Bad pagination cursors should return a safe JSON error."""
    resp = client.get("/api/v1/sessions?cursor=not-valid")

    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "session_read_failed"
    assert "Failed to load saved sessions" in body["message"]


def test_sessions_endpoint_skips_corrupt_job_result(client):
    """M5: a single corrupt session blob is skipped-and-warned, not fatal — the
    session list must not 500 the whole dashboard on one bad row."""
    _seed_job(
        "session-1",
        status="done",
        filename="voice.wav",
        result={"analysis": {"pitch": {}}},
    )
    _corrupt_job_result("session-1")

    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    assert resp.json()["items"] == []
