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

from vocal_analyzer.storage.jobs import Job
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
    with pytest.raises(WorkerReachedError):
        record = practice_api.PracticeRecordCreate(
            record_id="0a9100d0-0000-4000-8000-000000000001", duration_seconds=1, exercise="test"
        )
        asyncio.run(practice_api.create_practice_record(record, Response()))
    assert worker_threads and worker_threads[0] != loop_thread


def test_practice_records_api_roundtrip(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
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
        lambda: tmp_path / "practice.json",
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
        lambda: tmp_path / "practice.json",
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
            "record_id": "0a9100d0-0000-4000-8000-000000000006",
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


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced")
def test_practice_save_on_unreadable_file_is_refused(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    path.write_text("[]\n", encoding="utf-8")
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    path.chmod(0o000)
    try:
        resp = client.post(
            "/api/v1/practice-records",
            json={"record_id": "0a9100d0-0000-4000-8000-000000000007", "duration_seconds": 60.0},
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
        json={"record_id": "0a9100d0-0000-4000-8000-000000000008", "duration_seconds": 60.0},
    )
    assert resp.status_code == 201
    assert [item["id"] for item in client.get("/api/v1/practice-records").json()["items"]] == [
        resp.json()["id"]
    ]
    (aside,) = tmp_path.glob("practice.json.corrupt-*")
    assert aside.read_bytes() == b"[\xff]"


def test_practice_record_post_accepts_and_returns_session_id(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.json"
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "record_id": "0a9100d0-0000-4000-8000-000000000009",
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
    assert listed[0]["session_id"] == "abc12345"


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
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    body = {"duration_seconds": 10.0} if record_id is None else {
        "duration_seconds": 10.0,
        "record_id": record_id,
    }

    response = client.post("/api/v1/practice-records", json=body)

    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    assert not path.exists()


def test_free_practice_context_roundtrips_create_and_list(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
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
    [stored] = json.loads(path.read_text())
    [listed] = listing.json()["items"]
    for row in [response.json(), stored, listed]:
        assert row["id"] == "1e2d3c4b-5a69-4788-9a0b-1c2d3e4f5a6b"
        assert row["duration_seconds"] == 5
        assert row["context"]["exercise"] is None
        assert row["context"]["score_method"] is None
        assert row["context"]["target"]["goal_fingerprint"] is None
        assert row["context"]["supplied"]["text_ids"] is None


def test_practice_record_without_an_id_is_refused_even_with_a_context(
    client, tmp_path, monkeypatch
):
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())

    created = client.post(
        "/api/v1/practice-records", json={"duration_seconds": 5, "context": context}
    )

    assert created.status_code == 422
    assert not path.exists()


def test_a_stored_twelve_hex_record_lists_links_and_deletes(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    analysis_runtime._get_job_store().create(
        Job.new(id="hexanalysis", input={"record_id": "0123456789ab"})
    )
    path.write_text(
        json.dumps(
            [
                {
                    "id": "0123456789ab",
                    "timestamp": "2026-07-01T00:00:00+00:00",
                    "duration_seconds": 30,
                    "percent_in_target": None,
                    "session_id": "hexanalysis",
                }
            ]
        )
    )

    [listed] = client.get("/api/v1/practice-records").json()["items"]
    assert (listed["id"], listed["session_id"]) == ("0123456789ab", "hexanalysis")
    assert client.get("/api/v1/jobs/hexanalysis").status_code == 200

    assert client.delete("/api/v1/practice-records/0123456789ab").status_code == 204
    assert client.get("/api/v1/practice-records").json()["items"] == []
    assert json.loads((tmp_path / "practice_deleted_ids.json").read_text()) == ["0123456789ab"]


@pytest.mark.parametrize("unit", ["hz", "cents"])
def test_practice_offsets_context_and_retry_roundtrip(client, tmp_path, monkeypatch, unit):
    path = tmp_path / "practice.json"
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
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.json"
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
    path = tmp_path / "practice.json"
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


def test_practice_retry_repairs_missing_analysis_link(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.json"
    )
    store = analysis_runtime._get_job_store()
    store.create(
        Job.new(id="replacement", input={"record_id": "4e7e0000-0000-4000-8000-000000000001"})
    )
    first = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 5,
            "record_id": "4e7e0000-0000-4000-8000-000000000001",
            "session_id": "deleted",
            "self_rating": 4,
        },
    )
    assert first.status_code == 201
    retry = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 5,
            "record_id": "4e7e0000-0000-4000-8000-000000000001",
            "session_id": "replacement",
            "self_rating": 4,
        },
    )
    assert retry.status_code == 200
    assert retry.json()["session_id"] == "replacement"
    assert retry.json()["duration_seconds"] == 5
    assert retry.json()["self_rating"] == 4
    listed = client.get("/api/v1/practice-records").json()["items"]
    assert [row["session_id"] for row in listed] == ["replacement"]


@pytest.mark.parametrize("take_id", [None, "different-take"])
def test_practice_retry_refuses_unrelated_analysis(client, tmp_path, monkeypatch, take_id):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.json"
    )
    analysis_runtime._get_job_store().create(
        Job.new(id="other-analysis", input={"record_id": take_id})
    )
    client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 3,
            "record_id": "7a4e0000-0000-4000-8000-00000000000a",
            "session_id": "deleted",
        },
    )
    retry = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 3,
            "record_id": "7a4e0000-0000-4000-8000-00000000000a",
            "session_id": "other-analysis",
        },
    )
    assert retry.status_code == 409
    assert retry.json()["code"] == "practice_record_conflict"
    listed = client.get("/api/v1/practice-records").json()["items"]
    assert [(row["session_id"], row["duration_seconds"]) for row in listed] == [("deleted", 3)]
