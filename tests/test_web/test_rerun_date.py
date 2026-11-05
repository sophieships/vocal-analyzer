"""A re-analysis keeps the date of the take it re-ran (#1334)."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import UTC, datetime

import pytest

from tests.helpers.web_api import _enter_analysis_patches, _session_items
from vocal_analyzer.storage.backup_archive import read_archive

TAKEN = "2026-10-28T20:14:00+00:00"


class _Clock(datetime):
    """``datetime`` whose ``now`` is the moment a test sets."""

    moment: datetime

    @classmethod
    def now(cls, tz=None):
        return cls.moment


@pytest.fixture
def clock(monkeypatch) -> type[_Clock]:
    monkeypatch.setattr(_Clock, "moment", datetime(2026, 10, 28, 20, 14, tzinfo=UTC), raising=False)
    monkeypatch.setattr("vocal_analyzer.storage.jobs.datetime", _Clock)
    return _Clock


def _take(client) -> str:
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("take.wav", b"RIFF....WAVE", "audio/wav")},
            data={"label": "Morning siren"},
        )
    assert resp.status_code == 200, resp.text
    return resp.json()["job_id"]


def _rerun(client, session_id: str) -> str:
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        resp = client.post(f"/api/v1/sessions/{session_id}/jobs", data={"pitch_ceiling": "800"})
    assert resp.status_code == 200, resp.text
    return resp.json()["job_id"]


def test_a_take_rerun_two_days_later_keeps_its_date_in_the_list_reading_and_backup(
    client, clock, tmp_path
):
    take = _take(client)
    clock.moment = datetime(2026, 10, 30, 19, 53, tzinfo=UTC)

    rerun = _rerun(client, take)

    assert [(s["id"], s["timestamp"]) for s in _session_items(client)] == [(rerun, TAKEN)]
    assert client.get(f"/api/v1/sessions/{rerun}").json()["timestamp"] == TAKEN
    # The re-analysis time stays on the job.
    assert client.get(f"/api/v1/jobs/{rerun}").json()["updated_at"] == "2026-10-30T19:53:00+00:00"
    backup = tmp_path / "backup.vab"
    backup.write_bytes(client.get("/api/v1/backup").content)
    sessions = read_archive(backup).manifest["sessions"]
    assert [(row["session"]["id"], row["session"]["timestamp"]) for row in sessions] == [
        (rerun, TAKEN)
    ]


def test_a_rerun_of_a_rerun_keeps_the_first_takes_date(client, clock):
    take = _take(client)
    clock.moment = datetime(2026, 10, 30, 19, 53, tzinfo=UTC)
    first = _rerun(client, take)
    clock.moment = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)

    second = _rerun(client, first)

    assert [(s["id"], s["timestamp"]) for s in _session_items(client)] == [(second, TAKEN)]
