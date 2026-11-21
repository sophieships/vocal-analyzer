"""The worker's progress and completion writes, through ``_update_job``."""

from __future__ import annotations

from tests.helpers.web_api import _seed_job
from vocal_analyzer.web import analysis_runtime


def test_held_label_survives_completion_into_the_session_list(client, monkeypatch):
    """The whole link rests on this seam: a held take's label ('Practice —
    Pitch glide') must survive _mark_job_terminal's filename fallback (gated
    on label is None) and surface in GET /sessions, or the dedupe stops
    matching and every saved take completes as 'realtime-session.wav'."""

    def worker(fn, job_id, *args, attempt, **kwargs):
        analysis_runtime._update_job(
            job_id, expect=("queued", attempt), to="analyzing", message="Analyzing..."
        )
        analysis_runtime._mark_job_terminal(job_id, expect=("analyzing", attempt), to="done")

    monkeypatch.setattr(analysis_runtime._executor, "submit", worker)
    _seed_job("held-label", status="held", filename="realtime-session.wav")
    analysis_runtime._get_job_store().update("held-label", label="Practice — Pitch glide")

    resp = client.post("/api/v1/jobs/held-label/analyze")
    assert resp.status_code == 202

    items = client.get("/api/v1/sessions").json()["items"]
    listed = next(item for item in items if item["id"] == "held-label")
    assert listed["label"] == "Practice — Pitch glide"
