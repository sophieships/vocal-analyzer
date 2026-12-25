"""GET /api/v1/sessions: following the cursor past sessions that cannot be read."""

from __future__ import annotations

from datetime import UTC, datetime

from tests.helpers.web_api import _corrupt_job_result, _seed_job


def test_session_list_reaches_an_older_session_past_unreadable_newer_ones(client):
    for day, job_id in enumerate(["good", "bad-1", "bad-2"], start=1):
        _seed_job(
            job_id,
            status="done",
            result={"metrics": []},
            last_heartbeat=datetime(2026, 4, day, tzinfo=UTC).timestamp(),
        )
    _corrupt_job_result("bad-1")
    _corrupt_job_result("bad-2")

    first = client.get("/api/v1/sessions", params={"limit": 2}).json()
    assert first["items"] == []
    assert first["next_cursor"] is not None

    second = client.get(
        "/api/v1/sessions", params={"limit": 2, "cursor": first["next_cursor"]}
    ).json()
    assert [item["id"] for item in second["items"]] == ["good"]
    assert second["next_cursor"] is None
