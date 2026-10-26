"""Reading a saved session under the chosen (feminine_goal) profile.

Classification and the summary-rebuild fallback are read against the chosen
goal's bands; tracking only has none, so the tests pin the feminine goal.
"""

from __future__ import annotations

import logging

from tests.helpers.web_api import _session_items, _upload_with_analysis
from vocal_analyzer.summaries import presentation
from vocal_analyzer.web import analysis_runtime, results_view


def test_get_session_metrics_carry_classification_regardless_of_global_flag(client, feminine_goal):
    """Classification is a display decision the CLIENT gates per surface
    (gender-prefs.ts: surface_display override → global default). The web read
    path therefore always attaches it — a surface pinned "on" needs the data
    even while the global default is off. Config isolation comes from the
    client fixture."""
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    before = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["metrics"]
    assert any(m.get("classification") for m in before), "fixture should classify by default"

    assert client.put("/api/v1/config", json={"show_classification": False}).status_code == 200

    after = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["metrics"]
    assert any(m.get("classification") for m in after), (
        "the payload keeps classification when the global flag is off — "
        "showing it is the per-surface client decision"
    )


def test_get_session_summary_failure_keeps_the_rebuilt_metrics(
    client, feminine_goal, monkeypatch, caplog
):
    """The summary rebuild is nested in its own try: prose is decoration next
    to the metrics, so a summary defect must fall back to the STORED summary
    only (with a warning) — it must not discard the successfully rebuilt
    metrics/evidence/targets and silently serve the fully stale payload."""

    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    # Move the personal target so the rebuilt target state differs from storage.
    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 220, "high": 280}}},
    )
    assert resp.status_code == 200

    stored_summary = analysis_runtime._get_job_store().get(session_id).result["summary"]

    def _boom(*_args, **_kwargs):
        raise RuntimeError("summary prose surprise")

    monkeypatch.setattr(presentation, "generate_summary", _boom)

    with caplog.at_level(logging.WARNING, logger=results_view.logger.name):
        served = client.get(f"/api/v1/sessions/{session_id}?profile=current").json()["result"]

    # Metrics still rebuilt through the live override — not the stale payload.
    f0 = next(m for m in served["metrics"] if m["key"] == "f0")
    assert f0["classification"] == "feminine"
    assert f0["extras"]["target_state"] == "below"
    assert served["targets"]["pitch"] == {"low": 220.0, "high": 280.0}
    # Only the summary degraded, to the stored paragraph.
    assert served["summary"] == stored_summary
    assert any("live-profile summary rebuild failed" in rec.message for rec in caplog.records), (
        "the summary-only fallback must be logged"
    )
