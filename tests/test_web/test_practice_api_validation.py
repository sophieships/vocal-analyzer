"""Tests for what the practice-record endpoint refuses before it writes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_WESPEAKER_ARTIFACT_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
_WESPEAKER_PREPROCESSING_ID = "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5"


def test_practice_record_rejects_out_of_range_self_rating(client, tmp_path, monkeypatch):
    """The DTO bounds (ge=1, le=5) turn a bad rating into a 422 client error —
    without them it would reach PracticeRecord.__post_init__ as a 500."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    for bad in (0, 6):
        resp = client.post(
            "/api/v1/practice-records",
            json={"duration_seconds": 10, "percent_in_target": 50, "self_rating": bad},
        )
        assert resp.status_code == 422


@pytest.mark.parametrize("bad", [
    {"error_unit": "cents", "median_offset": float("nan")},
])
def test_practice_details_rejected_before_write(client, tmp_path, monkeypatch, bad):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    response = client.post("/api/v1/practice-records", content=json.dumps({
        "duration_seconds": 5, **bad,
    }), headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    json.dumps(response.json(), allow_nan=False)
    assert not path.exists()


def test_nested_nonfinite_context_and_segment_scores_have_json_safe_errors(client):
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    context["feedback"]["intervals"][0]["start_s"] = float("nan")
    for details in [
        {"context": context},
        {"segment_scores": [dict(segment_id="s", percent_within=None,
                                median_offset=float("inf"), offset_iqr=None, scored_seconds=1,
                                goal_dwell_s=None, error_unit="cents",
                                eligible=False, reason=None)]},
    ]:
        response = client.post("/api/v1/practice-records", content=json.dumps({
            "duration_seconds": 5, **details,
        }), headers={"content-type": "application/json"})
        assert response.status_code == 422
        json.dumps(response.json(), allow_nan=False)
