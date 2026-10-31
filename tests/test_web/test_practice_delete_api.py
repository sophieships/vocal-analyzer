"""Deleting practice records through the API: the endpoint, its disk failures, and the
committed-deletion guard that refuses a delayed create."""

from __future__ import annotations

import sqlite3
from contextlib import closing

from vocal_analyzer.web import practice_api

_WESPEAKER_ARTIFACT_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
_WESPEAKER_PREPROCESSING_ID = "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5"


def test_delete_practice_record_endpoint(client, tmp_path, monkeypatch):
    """DELETE removes exactly the named record (204) and answers an honest
    404 for unknown ids — the Recordings row delete leans on both."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    created = client.post(
        "/api/v1/practice-records",
        json={
            "record_id": "d0d0d0d0-0000-4000-8000-000000000001",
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

    def fail(_id):
        raise OSError("disk full")

    monkeypatch.setattr(practice_api, "delete_practice_record", fail)

    resp = client.delete("/api/v1/practice-records/whatever")
    assert resp.status_code == 500
    assert resp.json()["code"] == "practice_delete_failed"


def test_committed_practice_delete_refuses_delayed_create(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    payload = {"record_id": "de1e7ed0-0000-4000-8000-000000000001", "duration_seconds": 3}
    assert client.post("/api/v1/practice-records", json=payload).status_code == 201
    deleted = client.delete("/api/v1/practice-records/de1e7ed0-0000-4000-8000-000000000001")
    assert deleted.status_code == 204
    response = client.post("/api/v1/practice-records", json=payload)
    assert response.status_code == 409
    assert response.json()["code"] == "practice_record_deleted"
    assert client.get("/api/v1/practice-records").json()["items"] == []
    assert (
        client.post(
            "/api/v1/practice-records",
            json={**payload, "record_id": "0e400000-0000-4000-8000-000000000002"},
        ).status_code
        == 201
    )
    assert client.post("/api/v1/practice-records", json=payload).status_code == 409
    listed = client.get("/api/v1/practice-records").json()
    assert [row["id"] for row in listed["items"]] == ["0e400000-0000-4000-8000-000000000002"]
    assert listed["deleted_ids"] == ["de1e7ed0-0000-4000-8000-000000000001"]


def test_unreadable_deletion_history_blocks_the_import_until_it_is_fixed(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    (tmp_path / "practice_records.json").write_text(
        '[{"id": "cee70000-0000-4000-8000-000000000003", '
        '"timestamp": "2026-10-01T00:00:00+00:00", "duration_seconds": 3}]'
    )
    path = tmp_path / "practice_deleted_ids.json"
    path.write_text("{")
    for response in [
        client.post(
            "/api/v1/practice-records",
            json={"record_id": "0e400000-0000-4000-8000-000000000002", "duration_seconds": 4},
        ),
        client.delete("/api/v1/practice-records/cee70000-0000-4000-8000-000000000003"),
        client.delete("/api/v1/practice-records/unknown"),
        client.get("/api/v1/practice-records"),
    ]:
        assert response.status_code == 503
        assert response.json()["code"] == "practice_history_unreadable"
        assert response.json()["message"] == (
            "Practice history (practice_deleted_ids.json in the data folder) could not be "
            "read, so it was not imported. Restore the file and reload the page; the import "
            "then runs again."
        )
    assert path.read_text() == "{"
    with closing(sqlite3.connect(tmp_path / "practice.db")) as conn:
        assert conn.execute("SELECT count(*) FROM records").fetchone() == (0,)
    path.write_text("[]")
    assert [row["id"] for row in client.get("/api/v1/practice-records").json()["items"]] == [
        "cee70000-0000-4000-8000-000000000003"
    ]


def test_deleted_record_refusal_passes_a_validation_handler():
    """The create endpoint maps the refusal to 409 whatever its clause order: a handler that
    catches ValueError first, as the 422 branch does, lets the refusal through."""
    from vocal_analyzer.web.practice_records import PracticeRecordDeletedError

    def handled() -> int:
        try:
            raise PracticeRecordDeletedError("This practice record was deleted.")
        except ValueError:
            return 422
        except PracticeRecordDeletedError:
            return 409

    assert handled() == 409
