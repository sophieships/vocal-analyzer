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
        lambda: tmp_path / "practice.json",
    )
    for bad in (0, 6):
        resp = client.post(
            "/api/v1/practice-records",
            json={"duration_seconds": 10, "percent_in_target": 50, "self_rating": bad},
        )
        assert resp.status_code == 422


def test_practice_record_rejects_out_of_range(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": -1, "percent_in_target": 150},
    )
    assert resp.status_code == 422


def test_practice_record_rejects_unpaired_band(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 10, "percent_in_target": 50, "target_low": 145},
    )
    assert resp.status_code == 422


def test_practice_record_rejects_uncoupled_percent_and_band(client, tmp_path, monkeypatch):
    """percent_in_target exists exactly when a band does (the DTO's documented
    contract): a percentage with no band to score against, or a band whose
    take mysteriously has no score, are both malformed writes — 422, not a
    silently stored contradiction."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    percent_without_band = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 10.0, "percent_in_target": 50.0},
    )
    assert percent_without_band.status_code == 422
    band_without_percent = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 10.0, "target_low": 145.0, "target_high": 175.0},
    )
    assert band_without_percent.status_code == 422


def test_practice_record_rejects_inverted_band(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 10,
            "percent_in_target": 50,
            "target_low": 200,
            "target_high": 150,
        },
    )
    assert resp.status_code == 422


@pytest.mark.parametrize("bad", [
    {"error_unit": "cents", "median_offset": float("nan")},
    {"offset_iqr": -1},
    {"segment_scores": [dict(segment_id="s", percent_within=None, median_offset=None,
                            offset_iqr=None, scored_seconds=1, goal_dwell_s=None,
                            error_unit="hz", eligible=False, reason=None)] * 9},
    {"segment_scores": [dict(segment_id="s", percent_within=500, median_offset=None,
                            offset_iqr=None, scored_seconds=1, goal_dwell_s=None,
                            error_unit="hz", eligible=False, reason=None)]},
    {"chain_vowel": "oo"},
    {"median_offset": 10},
    {"scored_seconds": float("inf")},
    {"phrase_text": "x" * 501},
])
def test_practice_details_rejected_before_write(client, tmp_path, monkeypatch, bad):
    path = tmp_path / "practice.json"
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


def test_practice_record_refuses_a_context_for_another_record(client, tmp_path, monkeypatch):
    """A take context names the record it belongs to; a body that saves it under another id
    is refused before anything is written."""
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    response = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 5, "record_id": "body-says-this", "context": context},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    assert not path.exists()
