"""Result payloads presented against the chosen goal: the completed upload's
classification, the resolved target bands and overrides on a job result, the
display pipeline's error tolerance, and the summary policy a saved preference
sets. Each test chooses the feminine reference first; an unchosen goal has no
bands."""

from __future__ import annotations

import logging
from contextlib import ExitStack
from unittest.mock import patch

import numpy as np
import pytest

from tests.helpers.web_api import (
    PRESENTATION,
    WEB_EXTRACT_TIMELINE,
    _enter_analysis_patches,
    _FakeAnalysisResult,
    _FakeTimeline,
    _session_items,
    _upload,
    _upload_with_analysis,
)
from vocal_analyzer.summaries import presentation
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.web import results_view


def test_upload_happy_path_returns_completed_result(client, feminine_goal):
    """Uploading audio should synchronously produce a completed result in tests."""
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        timeline_mock = stack.enter_context(
            patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline())
        )
        segment_formants_mock = stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    status_resp = client.get(f"/api/v1/jobs/{job_id}")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "done"
    assert status_resp.json()["filename"] == "voice.wav"

    result_resp = client.get(f"/api/v1/jobs/{job_id}")
    assert result_resp.status_code == 200
    payload = result_resp.json()["result"]
    assert set(payload["ranges"]) == {"pitch", "formant_dispersion"}
    assert payload["ranges"]["formant_dispersion"]["metric_name"] == "Formant Dispersion"
    assert payload["summary"] == "Looks good."
    assert payload["transcript"]["full_text"] == "hello world"
    assert payload["transcript"]["backend_name"] == "faster-whisper"
    assert payload["transcript_status"] == {
        "state": "available",
        "model": "small",
        "requested_backend": "auto",
        "backend": "faster-whisper",
    }
    assert payload["timeline"]["word_segments"] == [
        {"text": "hello", "start": 0.0, "end": 0.5},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    assert payload["alignment"]["backend_name"] == "transcript"
    assert payload["alignment"]["requested_backend"] == "transcript"
    assert payload["alignment"]["language"] == "en"
    assert payload["alignment"]["word_status"] == {
        "state": "available",
        "reason": "transcript_segments",
    }
    assert payload["alignment"]["phone_status"]["state"] == "unavailable"
    assert payload["alignment"]["phone_status"]["reason"] == "phone_model_unavailable"
    assert payload["alignment"]["vowel_status"]["reason"] == "phone_model_unavailable"
    assert payload["alignment"]["word_segments"] == [
        {"text": "hello", "start": 0.0, "end": 0.5},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    # New canonical metrics array — single source of truth for the dashboard.
    assert "metrics" in payload
    assert isinstance(payload["metrics"], list) and payload["metrics"]
    metric_keys = {m["key"] for m in payload["metrics"]}
    assert {"f0", "formant_dispersion"} <= metric_keys  # PRIMARY
    assert {"hnr_db", "vtl_cm", "pitch_range"} <= metric_keys  # SECONDARY
    f0_metric = next(m for m in payload["metrics"] if m["key"] == "f0")
    assert f0_metric["category"] == "primary"
    assert f0_metric["classification"] == "feminine"
    assert f0_metric["formatted_value"] == "205.0 Hz"
    assert f0_metric["tooltip"]
    assert f0_metric["extras"]["evidence_status"]["tier"] == "externally anchored"
    # Structured per-metric confidence travels alongside the metrics
    # array so the dashboard can surface degraded-metric badges without
    # pattern-matching on warning text.
    assert payload["metric_evidence"]["pitch"] == {
        "confidence": "high",
        "reasons": [],
    }
    assert payload["metric_evidence"]["resonance"]["confidence"] == "low"
    assert "high_f0_burg_instability" in payload["metric_evidence"]["resonance"]["reasons"]
    # Evidence status is a separate acoustic-boundary payload, distinct
    # from per-recording measurement confidence.
    assert payload["evidence_status"]["schema_version"] == "metric-evidence-status-v1"
    assert "do not claim perceived gender" in payload["evidence_status"]["validation_boundary"]
    assert payload["evidence_status"]["counts"]["externally anchored"] >= 4
    evidence_by_key = {row["key"]: row for row in payload["evidence_status"]["metrics"]}
    assert evidence_by_key["f0"]["tier"] == "externally anchored"
    assert evidence_by_key["formant_dispersion"]["tier"] == "continuity-tested"
    # Vowel chart SVGs are populated only when per-vowel data exists; this
    # synthetic fixture has whole-recording formants only, so both should
    # come back as null rather than empty strings.
    assert "vowel_space_svg" in payload
    assert "vowel_bars_svg" in payload
    assert payload["vowel_space_svg"] is None
    assert payload["vowel_bars_svg"] is None
    timeline_mock.assert_called_once()
    workspace_passed_to_timeline = timeline_mock.call_args.args[0]
    assert workspace_passed_to_timeline.formant_analysis.formant is not None
    segment_formants_mock.assert_called_once()
    assert segment_formants_mock.call_args.kwargs["max_formant"] == 5250.0
    assert segment_formants_mock.call_args.kwargs["pitch_median_hz"] == 205.0
    # Identity check, not just non-None: a regression that threaded a
    # freshly-constructed Formant (instead of the workspace's prepared
    # one) would still be non-None but would defeat the reuse goal.
    assert (
        segment_formants_mock.call_args.kwargs["formant_obj"]
        is workspace_passed_to_timeline.formant_analysis.formant
    )
    # voiced_times moved from kwarg to required third positional.
    assert np.array_equal(
        segment_formants_mock.call_args.args[2],
        np.array([0.1, 0.2, 0.3]),
    )


def test_job_result_includes_resolved_targets(client, feminine_goal):
    """The fresh-analysis blob must carry ``targets`` itself: GET /jobs/{id}
    serves the stored result verbatim (no read-time refresh), and the Studio
    verdict + bay meters render from it right after an upload — losing this
    field silently downgrades the verdict to the generic sentence."""
    job_id = _upload_with_analysis(client)

    resp = client.get(f"/api/v1/jobs/{job_id}")
    assert resp.status_code == 200
    targets = resp.json()["result"]["targets"]
    assert set(targets) == {"pitch", "resonance", "expressiveness"}
    assert targets["pitch"] == {"low": 165.0, "high": 255.0}  # base feminine band
    assert targets["expressiveness"] == {"low": 3.0, "high": 6.0}


def test_job_result_includes_expressiveness_override(client, feminine_goal):
    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"expressiveness": {"low": 2.5, "high": 5.5}}},
    )
    assert resp.status_code == 200

    job_id = _upload_with_analysis(client)

    targets = client.get(f"/api/v1/jobs/{job_id}").json()["result"]["targets"]
    assert targets["expressiveness"] == {"low": 2.5, "high": 5.5}


def test_get_session_survives_display_pipeline_surprises(
    client, feminine_goal, monkeypatch, caplog
):
    """The recompute's fallback contract is "never fail the session view":
    even an exception type nobody anticipated (here AttributeError from the
    display pipeline) must degrade to the stored payloads, not a 500 — and the
    deliberate stale fallback must be LOUD in logs (error, not a warning):
    every read of the session is now serving data the current preferences no
    longer describe."""

    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]
    stored_metrics = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["metrics"]

    def _boom(*_args, **_kwargs):
        raise AttributeError("display pipeline surprise")

    monkeypatch.setattr(presentation, "build_metric_displays", _boom)

    with caplog.at_level(logging.ERROR, logger=results_view.logger.name):
        resp = client.get(f"/api/v1/sessions/{session_id}")
    assert resp.status_code == 200
    assert resp.json()["result"]["metrics"] == stored_metrics
    assert any(
        rec.levelno == logging.ERROR and "would not rebuild through the live profile" in rec.message
        for rec in caplog.records
    ), "the stale fallback must log at ERROR severity"


def test_stale_fallback_still_resolves_headline_method_versions(monkeypatch):
    """A stored report from before method_versions existed, whose display no
    longer rebuilds, still tells Compare which headline methods it used."""
    result = _FakeAnalysisResult()._result
    result.analysis_method_version = {"formants.formant_dispersion_hz": "2"}

    def _boom(*_args, **_kwargs):
        raise AttributeError("display pipeline surprise")

    monkeypatch.setattr(presentation, "build_metric_displays", _boom)
    payload = results_view._result_with_live_metrics({"analysis": result.to_dict()}, "test")

    assert payload is not None
    assert payload["method_versions"] == {
        "f0": "1",
        "formant_dispersion": "2",
        "resonance_scale": "1",
        "pitch_expressiveness": "1",
    }


@pytest.mark.parametrize("coding", [True, False])
def test_write_summary_uses_resolved_policy(client, feminine_goal, coding):
    client.put("/api/v1/config", json={"show_classification": coding})
    client.patch(
        "/api/v1/preferences", json={"target_overrides": {"pitch": {"low": 220, "high": 280}}}
    )
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        summary = stack.enter_context(
            patch(f"{PRESENTATION}.generate_summary", wraps=generate_summary)
        )
        response = _upload(client)
    assert response.status_code == 200
    policy = summary.call_args.kwargs["profile"]
    assert policy.target_bands["pitch"].low == 220
    assert summary.call_args.kwargs["show_classification"] is coding
    payload = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()["result"]
    assert payload is not None
    pitch = next(m for m in payload["metrics"] if m["key"] == "f0")
    assert pitch["classification"] == "feminine"
    assert pitch["extras"]["target_state"] == "below"
    assert ("feminine reference range" in payload["summary"]) is coding
