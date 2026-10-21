"""Tests for the practice-record endpoints."""

from __future__ import annotations

import asyncio
import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from starlette.responses import Response

from vocal_analyzer.web import (
    api,
)

WEB_RUNTIME = "vocal_analyzer.web.analysis_runtime"
PRESENTATION = "vocal_analyzer.summaries.presentation"

WEB_RUN_WORKSPACE_ANALYSIS = "vocal_analyzer.pipeline.analyze_workspace"
WEB_EXTRACT_TIMELINE = "vocal_analyzer.pipeline.extract_timeline_from_workspace"
_WESPEAKER_ARTIFACT_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
_WESPEAKER_PREPROCESSING_ID = "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5"


def test_create_practice_record_persists_off_event_loop(monkeypatch):
    class WorkerReachedError(Exception):
        pass

    loop_thread = threading.get_ident()
    worker_threads = []

    def persist(**kwargs):
        worker_threads.append(threading.get_ident())
        raise WorkerReachedError

    monkeypatch.setattr(api, "append_practice_record", persist)
    with pytest.raises(WorkerReachedError):
        record = api.PracticeRecordCreate(duration_seconds=1, exercise="test")
        asyncio.run(api.create_practice_record(record, Response()))
    assert worker_threads and worker_threads[0] != loop_thread


def test_practice_records_api_roundtrip(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 134.0,
            "percent_in_target": 68.0,
            "exercise": "pitch-slides",
            "exercise_id": "pitch-glide",
            "exercise_adherence": 75,
            "median_pitch_hz": 158.0,
            "target_low": 145.0,
            "target_high": 175.0,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["percent_in_target"] == 68.0
    assert "id" in body
    # The server stamps a valid ISO-8601 timestamp (load-bearing: records sort
    # lexicographically by it).
    datetime.fromisoformat(body["timestamp"])
    # Supplied optionals round-trip; an omitted optional comes back as null.
    assert body["median_pitch_hz"] == 158.0
    assert body["median_dispersion_hz"] is None

    listing = client.get("/api/v1/practice-records").json()
    assert len(listing["items"]) == 1
    item = listing["items"][0]
    assert item["exercise"] == "pitch-slides"
    assert item["exercise_id"] == "pitch-glide"
    assert item["exercise_adherence"] == 75
    assert item["dispersion_estimator"] is None
    assert item["target_low"] == 145.0 and item["target_high"] == 175.0
    assert item["median_dispersion_hz"] is None


def test_practice_record_server_stamps_the_live_resonance_estimator(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 12.0, "median_dispersion_hz": 1105.5},
    )
    assert resp.status_code == 201
    assert resp.json()["dispersion_estimator"] == "live_lpc_f1_f3_v1"
    item = client.get("/api/v1/practice-records").json()["items"][0]
    assert item["dispersion_estimator"] == "live_lpc_f1_f3_v1"
    assert item["median_dispersion_hz"] == 1105.5


def test_practice_record_accepts_a_bandless_take_via_endpoint(client, tmp_path, monkeypatch):
    """A take practiced with no pitch band targeted (tracking-only profile)
    POSTs with percent_in_target omitted — the wire contract the client's
    band-less save path depends on. It must land as an honest null through the
    full POST → store → GET path, never a fabricated 0%, and the band edges
    stay null alongside it."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 90.0,
            "exercise": "free practice",
            "median_pitch_hz": 171.0,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["percent_in_target"] is None
    assert body["median_pitch_hz"] == 171.0

    item = client.get("/api/v1/practice-records").json()["items"][0]
    assert item["percent_in_target"] is None
    assert item["target_low"] is None and item["target_high"] is None
    # An explicit JSON null is the same contract as omission.
    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 12.0, "percent_in_target": None},
    )
    assert resp.status_code == 201
    assert resp.json()["percent_in_target"] is None


def test_practice_record_guided_fields_roundtrip_via_endpoint(client, tmp_path, monkeypatch):
    """The guided-session fields survive the full POST → store → GET path, so a
    refactor that drops a passthrough kwarg in the handler fails loudly."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 42.0,
            "percent_in_target": 71.0,
            "target_low": 145.0,
            "target_high": 175.0,
            "self_rating": 4,
            "feedback_mode": "glance",
            "stage_kind": "drill",
            "plan_id": "guided-bright",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["self_rating"] == 4
    assert body["feedback_mode"] == "glance"
    assert body["stage_kind"] == "drill"
    assert body["plan_id"] == "guided-bright"

    item = client.get("/api/v1/practice-records").json()["items"][0]
    assert item["self_rating"] == 4
    assert item["feedback_mode"] == "glance"
    assert item["stage_kind"] == "drill"
    assert item["plan_id"] == "guided-bright"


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


def test_delete_practice_record_endpoint(client, tmp_path, monkeypatch):
    """DELETE removes exactly the named record (204) and answers an honest
    404 for unknown ids — Home's row delete leans on both."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    created = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 30.0,
            "percent_in_target": 50.0,
            "target_low": 145.0,
            "target_high": 175.0,
        },
    ).json()

    resp = client.delete(f"/api/v1/practice-records/{created['id']}")
    assert resp.status_code == 204

    assert client.get("/api/v1/practice-records").json()["items"] == []
    # Idempotence is the client's job; the server reports the truth.
    again = client.delete(f"/api/v1/practice-records/{created['id']}")
    assert again.status_code == 404
    assert again.json()["code"] == "practice_record_not_found"


def test_delete_practice_record_disk_failure_is_structured(client, monkeypatch):
    """Disk trouble must answer the same way the POST sibling does — a
    logged, coded 500 — never a bare framework traceback."""
    monkeypatch.setattr(
        api, "delete_practice_record", lambda _id: (_ for _ in ()).throw(OSError("disk full"))
    )

    resp = client.delete("/api/v1/practice-records/whatever")
    assert resp.status_code == 500
    assert resp.json()["code"] == "practice_delete_failed"


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced"
)
def test_practice_save_on_unreadable_file_is_refused(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    path.write_text("[]\n", encoding="utf-8")
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    path.chmod(0o000)
    try:
        resp = client.post(
            "/api/v1/practice-records",
            json={"duration_seconds": 60.0},
        )
    finally:
        path.chmod(0o644)

    assert resp.status_code == 500
    assert resp.json()["code"] == "practice_save_failed"
    assert path.read_text(encoding="utf-8") == "[]\n"


def test_practice_records_with_invalid_utf8_list_empty_then_save(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    path.write_bytes(b"[\xff]")
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)

    listing = client.get("/api/v1/practice-records")
    assert listing.status_code == 200
    assert listing.json()["items"] == []

    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 60.0},
    )
    assert resp.status_code == 201
    assert [item["id"] for item in client.get("/api/v1/practice-records").json()["items"]] == [
        resp.json()["id"]
    ]
    (aside,) = tmp_path.glob("practice.json.corrupt-*")
    assert aside.read_bytes() == b"[\xff]"


def test_practice_record_post_accepts_and_returns_session_id(client):
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 42.0,
            "percent_in_target": 61.5,
            "target_low": 145.0,
            "target_high": 175.0,
            "exercise": "Pitch glide",
            "session_id": "abc12345",
        },
    )

    assert resp.status_code == 201
    assert resp.json()["session_id"] == "abc12345"
    listed = client.get("/api/v1/practice-records").json()["items"]
    assert listed[0]["session_id"] == "abc12345"


def test_practice_record_post_is_idempotent_per_record_id(client, tmp_path, monkeypatch):
    """A retried Save (lost POST response) re-sends the same client-minted
    record_id; the second POST must no-op, leaving exactly one row (#341)."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    body = {
        "duration_seconds": 42.0,
        "percent_in_target": 61.5,
        "target_low": 145.0,
        "target_high": 175.0,
        "exercise": "Pitch glide",
        "session_id": "abc12345",
        "record_id": "recap-fixed-id",
    }

    first = client.post("/api/v1/practice-records", json=body)
    second = client.post("/api/v1/practice-records", json=body)

    assert first.status_code == 201
    assert second.status_code == 200
    # Both responses describe the same single record.
    assert first.json()["id"] == "recap-fixed-id"
    assert second.json()["id"] == "recap-fixed-id"

    listed = client.get("/api/v1/practice-records").json()["items"]
    assert [r["id"] for r in listed] == ["recap-fixed-id"]
    assert listed[0]["session_id"] == "abc12345"


def test_practice_record_record_id_respects_the_64_char_cap(client, tmp_path, monkeypatch):
    """The record_id field caps at 64 chars (the DTO contract): a 64-char id is
    accepted, 65 is rejected — so a client can't smuggle an unbounded key."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    base = {
        "duration_seconds": 10.0,
        "percent_in_target": 50.0,
        "target_low": 145.0,
        "target_high": 175.0,
    }

    at_cap = client.post("/api/v1/practice-records", json={**base, "record_id": "x" * 64})
    assert at_cap.status_code == 201
    assert at_cap.json()["id"] == "x" * 64

    over_cap = client.post("/api/v1/practice-records", json={**base, "record_id": "x" * 65})
    assert over_cap.status_code == 422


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


def test_free_practice_context_roundtrips_create_and_list(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context_free.json").read_text())
    response = client.post("/api/v1/practice-records", json={
        "duration_seconds": 5, "record_id": "free-take", "context": context,
    })
    assert response.status_code == 201
    listing = client.get("/api/v1/practice-records")
    assert listing.status_code == 200
    [stored] = json.loads(path.read_text())
    [listed] = listing.json()["items"]
    for row in [response.json(), stored, listed]:
        assert row["id"] == "free-take"
        assert row["duration_seconds"] == 5
        assert row["context"]["exercise"] is None
        assert row["context"]["score_method"] is None
        assert row["context"]["target"]["goal_fingerprint"] is None
        assert row["context"]["supplied"]["text_ids"] is None


@pytest.mark.parametrize("unit", ["hz", "cents"])
def test_practice_offsets_context_and_retry_roundtrip(client, tmp_path, monkeypatch, unit):
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    first = client.post("/api/v1/practice-records", json={
        "duration_seconds": 5, "record_id": "frozen-take", "error_unit": unit,
        "median_offset": 10, "offset_iqr": 2, "context": context,
    })
    assert first.status_code == 201
    before = path.read_bytes()
    retry = client.post("/api/v1/practice-records", json={
        "duration_seconds": 6, "record_id": "frozen-take",
    })
    assert retry.status_code == 200
    assert retry.json()["duration_seconds"] == 5
    assert path.read_bytes() == before
    [row] = client.get("/api/v1/practice-records").json()["items"]
    assert row["median_offset"] == 10
    assert row["error_unit"] == unit
    assert row["context"]["supplied"]["chain_step"] == 4
    assert row["context"]["target"]["anchor_source"] == "saved"


def test_practice_retry_with_identical_timestamp_returns_200(client, tmp_path, monkeypatch):
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path",
                        lambda: tmp_path / "practice.json")
    with patch("vocal_analyzer.web.api.datetime") as clock:
        clock.now.return_value = datetime(2026, 10, 19, tzinfo=UTC)
        first = client.post("/api/v1/practice-records", json={
            "duration_seconds": 5, "record_id": "same-time",
        })
        retry = client.post("/api/v1/practice-records", json={
            "duration_seconds": 7, "record_id": "same-time",
        })
    assert first.status_code == 201
    assert retry.status_code == 200
    assert retry.json()["duration_seconds"] == 5
