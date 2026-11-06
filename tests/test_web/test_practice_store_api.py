"""Practice-record endpoints over the practice.db file and the files older versions wrote."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing

import pytest

from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web import analysis_runtime


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced")
def test_practice_save_on_unreadable_file_is_refused(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    kept = client.post(
        "/api/v1/practice-records",
        json={"record_id": "0a9100d0-0000-4000-8000-000000000006", "duration_seconds": 30.0},
    )
    assert kept.status_code == 201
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
    assert [item["id"] for item in client.get("/api/v1/practice-records").json()["items"]] == [
        "0a9100d0-0000-4000-8000-000000000006"
    ]


def test_former_records_file_with_invalid_utf8_blocks_the_log_until_it_is_fixed(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: tmp_path / "practice.db"
    )
    former = tmp_path / "practice_records.json"
    former.write_bytes(b"[\xff]")

    listing = client.get("/api/v1/practice-records")
    assert listing.status_code == 503
    assert listing.json()["code"] == "practice_history_unreadable"
    assert "practice_records.json" in listing.json()["message"]
    assert former.read_bytes() == b"[\xff]"

    former.write_text("[]")
    resp = client.post(
        "/api/v1/practice-records",
        json={"record_id": "0a9100d0-0000-4000-8000-000000000008", "duration_seconds": 60.0},
    )
    assert resp.status_code == 201
    assert [item["id"] for item in client.get("/api/v1/practice-records").json()["items"]] == [
        "0a9100d0-0000-4000-8000-000000000008"
    ]


def test_a_stored_twelve_hex_record_lists_links_and_deletes(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.db"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    analysis_runtime._get_job_store().create(
        Job.new(id="hexanalysis", input={"record_id": "0123456789ab"})
    )
    (tmp_path / "practice_records.json").write_text(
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
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT record_id FROM tombstones").fetchall() == [("0123456789ab",)]
