"""Tests for the practice-record endpoints."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from starlette.responses import Response

from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web import analysis_runtime, practice_api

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

    monkeypatch.setattr(practice_api, "append_practice_record", persist)
    record = practice_api.PracticeRecordCreate(
        record_id="0a9100d0-0000-4000-8000-000000000001", duration_seconds=1, exercise="test"
    )
    response = Response()
    with pytest.raises(WorkerReachedError):
        asyncio.run(practice_api.create_practice_record(record, response))
    assert worker_threads and worker_threads[0] != loop_thread


def test_practice_records_api_roundtrip(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "record_id": "0a9100d0-0000-4000-8000-000000000002",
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


def test_practice_record_server_stamps_the_live_resonance_estimator(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "record_id": "0a9100d0-0000-4000-8000-000000000003",
            "duration_seconds": 12.0,
            "median_dispersion_hz": 1105.5,
        },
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
        lambda: tmp_path / "practice.db",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "record_id": "0a9100d0-0000-4000-8000-000000000004",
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
        json={
            "record_id": "0a9100d0-0000-4000-8000-000000000005",
            "duration_seconds": 12.0,
            "percent_in_target": None,
        },
    )
    assert resp.status_code == 201
    assert resp.json()["percent_in_target"] is None


@pytest.mark.parametrize("mode", ["glance", "blind"])
def test_practice_record_guided_fields_roundtrip_via_endpoint(client, tmp_path, monkeypatch, mode):
    """The guided-session fields survive the full POST → store → GET path, so a
    refactor that drops a passthrough kwarg in the handler fails loudly."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "record_id": "0a9100d0-0000-4000-8000-000000000006",
            "duration_seconds": 42.0,
            "percent_in_target": 71.0,
            "target_low": 145.0,
            "target_high": 175.0,
            "self_rating": 4,
            "feedback_mode": mode,
            "stage_kind": "drill",
            "plan_id": "guided-bright",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["self_rating"] == 4
    assert body["feedback_mode"] == mode
    assert body["stage_kind"] == "drill"
    assert body["plan_id"] == "guided-bright"

    item = client.get("/api/v1/practice-records").json()["items"][0]
    assert item["self_rating"] == 4
    assert item["feedback_mode"] == mode
    assert item["percent_in_target"] == 71.0
    assert item["stage_kind"] == "drill"
    assert item["plan_id"] == "guided-bright"


def test_a_record_lists_the_newest_analysis_made_for_its_id(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.db"
    )
    store = analysis_runtime._get_job_store()
    record_id = "0a9100d0-0000-4000-8000-000000000009"
    store.create(
        Job.new(id="take-analysis", input={"record_id": record_id}).with_updates(
            created_at="2026-06-01T00:00:00+00:00"
        )
    )
    store.create(Job.new(id="upload", input={}))
    body = {"record_id": record_id, "duration_seconds": 42.0, "exercise": "Pitch glide"}

    assert (
        client.post("/api/v1/practice-records", json={**body, "session_id": "upload"}).status_code
        == 422
    )
    resp = client.post("/api/v1/practice-records", json=body)
    store.create(
        Job.new(id="reanalysis", input={"record_id": record_id}).with_updates(
            created_at="2026-06-02T00:00:00+00:00"
        )
    )

    assert (resp.status_code, resp.json()["session_id"]) == (201, "take-analysis")
    listed = client.get("/api/v1/practice-records").json()["items"]
    assert [(row["id"], row["session_id"]) for row in listed] == [(record_id, "reanalysis")]


def test_practice_record_post_is_idempotent_per_record_id(client, tmp_path, monkeypatch):
    """A retried Save (lost POST response) re-sends the same client-minted
    record_id; the second POST must no-op, leaving exactly one row."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    body = {
        "duration_seconds": 42.0,
        "percent_in_target": 61.5,
        "target_low": 145.0,
        "target_high": 175.0,
        "exercise": "Pitch glide",
        "record_id": "f1ed0000-0000-4000-8000-000000000001",
    }

    first = client.post("/api/v1/practice-records", json=body)
    second = client.post("/api/v1/practice-records", json=body)

    assert first.status_code == 201
    assert second.status_code == 200
    # Both responses describe the same single record.
    assert first.json()["id"] == "f1ed0000-0000-4000-8000-000000000001"
    assert second.json()["id"] == "f1ed0000-0000-4000-8000-000000000001"

    listed = client.get("/api/v1/practice-records").json()["items"]
    assert [r["id"] for r in listed] == ["f1ed0000-0000-4000-8000-000000000001"]


@pytest.mark.parametrize(
    "record_id",
    [
        None,
        "0123456789ab",
        "00000000-0000-4000-8000-00000000000A",
        "{00000000-0000-4000-8000-000000000001}",
        "x" * 36,
    ],
)
def test_practice_record_create_needs_a_lowercase_uuid_record_id(
    client, tmp_path, monkeypatch, record_id
):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    body = (
        {"duration_seconds": 10.0}
        if record_id is None
        else {
            "duration_seconds": 10.0,
            "record_id": record_id,
        }
    )

    response = client.post("/api/v1/practice-records", json=body)

    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    assert not path.exists()


def test_free_practice_context_roundtrips_create_and_list(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context_free.json").read_text())
    response = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 5,
            "record_id": "1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a6b",
            "context": context,
        },
    )
    assert response.status_code == 201
    listing = client.get("/api/v1/practice-records")
    assert listing.status_code == 200
    with closing(sqlite3.connect(path)) as conn:
        [stored] = [json.loads(entry) for (entry,) in conn.execute("SELECT entry FROM records")]
    [listed] = listing.json()["items"]
    for row in [response.json(), stored, listed]:
        assert row["id"] == "1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a6b"
        assert row["duration_seconds"] == 5
        assert row["context"]["exercise"] is None
        assert row["context"]["score_method"] is None
        assert row["context"]["target"]["goal_fingerprint"] is None
        assert row["context"]["supplied"]["text_ids"] is None


def test_saved_reading_passage_survives_a_settings_change(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.db"
    )
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path", lambda: tmp_path / "preferences.json"
    )
    context = json.loads(Path("tests/fixtures/web/take_context_free.json").read_text())
    context["exercise"] = {
        "id": "phrase-read",
        "schema_version": "exercise-definition-v2",
        "definition_digest": "7caab0f03d1a5f96",
    }
    context["supplied"]["passage_id"] = "custom-b65694afc7bbabc2"
    response = client.post(
        "/api/v1/practice-records",
        json={
            "record_id": context["record_id"],
            "duration_seconds": 5,
            "context": context,
            "phrase_text": "Spring is here.",
        },
    )
    assert response.status_code == 201
    assert (
        client.patch(
            "/api/v1/preferences",
            json={"reading_passage": {"mode": "custom", "text": "It is summer."}},
        ).status_code
        == 200
    )
    saved = client.get("/api/v1/practice-records").json()["items"][0]
    assert saved["context"]["supplied"]["passage_id"] == "custom-b65694afc7bbabc2"
    assert saved["phrase_text"] == "Spring is here."


def test_practice_record_without_an_id_is_refused_even_with_a_context(
    client, tmp_path, monkeypatch
):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())

    created = client.post(
        "/api/v1/practice-records", json={"duration_seconds": 5, "context": context}
    )

    assert created.status_code == 422
    assert not path.exists()


@pytest.mark.parametrize("unit", ["hz", "cents"])
def test_practice_offsets_context_and_retry_roundtrip(client, tmp_path, monkeypatch, unit):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    first = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 5,
            "record_id": "0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c",
            "error_unit": unit,
            "median_offset": 10,
            "offset_iqr": 2,
            "context": context,
        },
    )
    assert first.status_code == 201
    before = path.read_bytes()
    retry = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 5,
            "record_id": "0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c",
            "error_unit": unit,
            "median_offset": 10,
            "offset_iqr": 2,
            "context": context,
        },
    )
    assert retry.status_code == 200
    assert retry.json()["duration_seconds"] == 5
    assert path.read_bytes() == before
    [row] = client.get("/api/v1/practice-records").json()["items"]
    assert row["median_offset"] == 10
    assert row["error_unit"] == unit
    assert row["context"]["supplied"]["chain_step"] == 4
    assert row["context"]["target"]["anchor_source"] == "saved"


def test_practice_retry_with_identical_timestamp_returns_200(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.db"
    )
    with patch("vocal_analyzer.web.practice_api.datetime") as clock:
        clock.now.return_value = datetime(2026, 10, 19, tzinfo=UTC)
        first = client.post(
            "/api/v1/practice-records",
            json={
                "duration_seconds": 5,
                "record_id": "5a3e0000-0000-4000-8000-000000000001",
            },
        )
        retry = client.post(
            "/api/v1/practice-records",
            json={
                "duration_seconds": 5,
                "record_id": "5a3e0000-0000-4000-8000-000000000001",
            },
        )
    assert first.status_code == 201
    assert retry.status_code == 200
    assert retry.json()["duration_seconds"] == 5


def test_practice_record_id_reused_for_a_different_take_is_refused(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    first = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 5,
            "record_id": "4e05ed00-0000-4000-8000-000000000001",
            "error_unit": "hz",
            "median_offset": 10,
        },
    )
    second = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 5,
            "record_id": "4e05ed00-0000-4000-8000-000000000001",
            "error_unit": "hz",
            "median_offset": 12,
        },
    )
    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["code"] == "practice_record_conflict"
    assert "4e05ed00-0000-4000-8000-000000000001" in second.json()["message"]
    [row] = client.get("/api/v1/practice-records").json()["items"]
    assert (row["id"], row["median_offset"]) == ("4e05ed00-0000-4000-8000-000000000001", 10)


def test_a_take_saved_again_with_another_rating_stores_the_new_rating(
    client, tmp_path, monkeypatch
):
    """Save stores the record before it submits the held job. When the submit fails, the
    person can rate the take again before pressing Save a second time."""
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    body = {
        "duration_seconds": 5,
        "record_id": "4e05ed00-0000-4000-8000-000000000002",
        "error_unit": "hz",
        "median_offset": 10,
    }
    first = client.post("/api/v1/practice-records", json={**body, "self_rating": 2})
    assert first.status_code == 201
    for rating in (4, None):
        again = client.post("/api/v1/practice-records", json={**body, "self_rating": rating})
        assert (again.status_code, again.json().get("self_rating")) == (200, rating)
        [row] = client.get("/api/v1/practice-records").json()["items"]
        assert row == {**first.json(), "self_rating": rating}

    other = client.post(
        "/api/v1/practice-records", json={**body, "median_offset": 12, "self_rating": 5}
    )
    assert other.status_code == 409
    [row] = client.get("/api/v1/practice-records").json()["items"]
    assert (row["median_offset"], row["self_rating"]) == (10, None)


def test_a_negative_cents_offset_round_trips_through_the_api(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)

    created = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 8,
            "record_id": "7d1c2b3a-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
            "error_unit": "cents",
            "median_offset": -287.5,
            "offset_iqr": 597.9788,
            "scored_seconds": 7.92,
        },
    )

    assert created.status_code == 201
    [row] = client.get("/api/v1/practice-records").json()["items"]
    assert (row["error_unit"], row["median_offset"], row["offset_iqr"], row["scored_seconds"]) == (
        "cents",
        -287.5,
        597.9788,
        7.92,
    )
