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
            json={
                "record_id": "0a9100d0-0000-4000-8000-0000000000ab",
                "duration_seconds": 10,
                "self_rating": bad,
            },
        )
        assert resp.status_code == 422
        assert resp.json()["message"].startswith("self_rating: Input should be")


def _segment_row(**overrides):
    return {
        "segment_id": "s",
        "percent_within": None,
        "median_offset": None,
        "offset_iqr": None,
        "scored_seconds": 1,
        "goal_dwell_s": None,
        "error_unit": "hz",
        "eligible": False,
        "reason": None,
        **overrides,
    }


@pytest.mark.parametrize(
    ("bad", "refusal"),
    [
        ({"error_unit": "cents", "median_offset": float("nan")}, "median_offset: Input should be"),
        ({"offset_iqr": -1}, "offset_iqr: Input should be greater than or equal to 0"),
        ({"segment_scores": [_segment_row()] * 9}, "segment_scores: Tuple should have at most 8"),
        (
            {"segment_scores": [_segment_row(percent_within=500)]},
            "segment_scores.0.percent_within: Input should be less than or equal to 100",
        ),
        ({"chain_vowel": "oo"}, "chain_vowel, chain_index and chain_step must be set together"),
        ({"median_offset": 10}, "median_offset requires error_unit"),
        ({"scored_seconds": float("inf")}, "scored_seconds: Input should be"),
        ({"phrase_text": "x" * 1001}, "phrase_text: String should have at most 1000 characters"),
    ],
)
def test_practice_details_rejected_before_write(client, tmp_path, monkeypatch, bad, refusal):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    response = client.post(
        "/api/v1/practice-records",
        content=json.dumps(
            {
                "record_id": "0a9100d0-0000-4000-8000-0000000000aa",
                "duration_seconds": 5,
                **bad,
            }
        ),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_failed"
    assert refusal in body["message"]
    assert "record_id" not in body["message"]
    json.dumps(body, allow_nan=False)
    assert not path.exists()


def test_nested_nonfinite_context_and_segment_scores_have_json_safe_errors(client):
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    context["feedback"]["intervals"][0]["start_s"] = float("nan")
    for details in [
        {"context": context},
        {
            "segment_scores": [
                dict(
                    segment_id="s",
                    percent_within=None,
                    median_offset=float("inf"),
                    offset_iqr=None,
                    scored_seconds=1,
                    goal_dwell_s=None,
                    error_unit="cents",
                    eligible=False,
                    reason=None,
                )
            ]
        },
    ]:
        response = client.post(
            "/api/v1/practice-records",
            content=json.dumps(
                {
                    "record_id": "0a9100d0-0000-4000-8000-0000000000ac",
                    "duration_seconds": 5,
                    **details,
                }
            ),
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 422
        assert "record_id" not in response.json()["message"]
        json.dumps(response.json(), allow_nan=False)


def test_validation_details_keep_each_error_and_send_a_nonfinite_input_as_text(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.db"
    )
    response = client.post(
        "/api/v1/practice-records",
        content=json.dumps(
            {
                "record_id": "0a9100d0-0000-4000-8000-0000000000ad",
                "duration_seconds": 5,
                "error_unit": "cents",
                "median_offset": float("nan"),
            }
        ),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["details"]["errors"] == [
        {
            "type": "finite_number",
            "loc": ["body", "median_offset"],
            "msg": "Input should be a finite number",
            "input": "nan",
        }
    ]
