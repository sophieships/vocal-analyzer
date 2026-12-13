"""A re-analysis keeps the date of the take it re-ran."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import UTC, datetime

import pytest

from tests.helpers.web_api import _enter_analysis_patches, _session_items
from tests.test_web.conftest import AnalysisExecutor, analysis_client
from tests.test_web.installed_backup_fixture import browser_import, isolate, restore, seed
from tests.test_web.test_backup_restore import _rewrite
from vocal_analyzer.storage.backup_archive import read_archive
from vocal_analyzer.storage.edited_transcripts import load_edited_transcript
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web import analysis_runtime, job_maintenance
from vocal_analyzer.web.practice_records import append_practice_record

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
    monkeypatch.setattr("vocal_analyzer.storage.job_rows.datetime", _Clock)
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


def _saved(job_id: str, created_at: str, **inputs: str) -> None:
    job = Job.new(id=job_id, input=inputs, filename="take.wav").with_updates(
        status="done", phase="done", label=job_id, created_at=created_at, updated_at=created_at
    )
    analysis_runtime._get_job_store().create(job)


def _record(record_id: str, timestamp: str) -> None:
    append_practice_record(
        record_id=record_id, duration_seconds=5.0, percent_in_target=None, timestamp=timestamp
    )


def test_startup_dates_an_older_practice_rerun_by_its_practice_record(client):
    _record("rec-old", "2026-10-28T20:38:21+00:00")
    _saved("old-rerun", "2026-10-30T19:53:11+00:00", rerun_of="gone", record_id="rec-old")
    _record("rec-take", "2026-10-29T08:00:05+00:00")
    _saved("take", "2026-10-29T08:00:00+00:00", record_id="rec-take")
    _record("rec-late", "2026-10-27T10:00:00+00:00")
    _saved("held", "2026-10-31T10:00:00+00:00", record_id="rec-late")
    _saved("upload-rerun", "2026-10-30T07:00:00+00:00", rerun_of="also-gone")

    job_maintenance.date_reruns_by_their_takes()
    job_maintenance.date_reruns_by_their_takes()

    store = analysis_runtime._get_job_store()
    dated = {job_id: store.get(job_id) for job_id in ("old-rerun", "take", "held", "upload-rerun")}
    assert {job_id: job.created_at for job_id, job in dated.items() if job} == {
        "old-rerun": "2026-10-28T20:38:21+00:00",
        "take": "2026-10-29T08:00:00+00:00",
        "held": "2026-10-31T10:00:00+00:00",
        "upload-rerun": "2026-10-30T07:00:00+00:00",
    }
    assert dated["old-rerun"] is not None
    assert dated["old-rerun"].updated_at == "2026-10-30T19:53:11+00:00"
    listed = [s["id"] for s in _session_items(client)]
    assert listed == ["held", "upload-rerun", "take", "old-rerun"]


def test_a_records_newest_analysis_of_one_recording_date_is_the_one_analysed_later(client):
    store = analysis_runtime._get_job_store()
    for job_id, analyzed in (
        ("b-source", "2026-10-28T20:15:00+00:00"),
        ("a-rerun", "2026-10-30T19:55:00+00:00"),
    ):
        job = Job.new(id=job_id, input={"record_id": "rec"}, filename="take.wav").with_updates(
            status="done",
            phase="done",
            label="Take",
            created_at="2026-10-28T20:14:00+00:00",
            updated_at=analyzed,
        )
        store.create(job)

    assert store.analyses_by_record() == {"rec": "a-rerun"}


@pytest.mark.requires_node
@pytest.mark.live_python
@pytest.mark.parametrize("newer_first", [True, False])
def test_pending_requests_round_trip_through_browser_and_installed(
    tmp_path, monkeypatch, newer_first
):
    source = isolate(monkeypatch, tmp_path / "source")
    seed(source)
    source.store.update("session1", created_at=TAKEN)
    archive = tmp_path / "installed.vab"
    with analysis_client(source.store, AnalysisExecutor()) as client:
        ids = []
        for fraction in ("123451", "123452"):
            moment = f"2026-10-30T19:53:00.{fraction}+00:00"
            monkeypatch.setattr("vocal_analyzer.web.sessions_api.utc_now", lambda t=moment: t)
            response = client.post(
                "/api/v1/sessions/session1/jobs", data={"transcript_source": "edited"}
            )
            assert response.status_code == 200, response.text
            ids.append(response.json()["job_id"])
        archive.write_bytes(client.get("/api/v1/backup").content)

    older, newer = ids
    order = (newer, older) if newer_first else (older, newer)
    exported = tmp_path / "browser.vab"
    browser = browser_import(archive, replay=(exported, *order))
    (kept,) = browser["sessions"]
    assert (kept["id"], kept["timestamp"], kept["audio"]) == (newer, TAKEN, 1000)
    assert kept["recordId"] == "rec-1"
    assert [word[0] for word in kept["edited"]] == ["hi", "there"]

    target = isolate(monkeypatch, tmp_path / "target")
    with analysis_client(target.store) as client, ExitStack() as stack:
        assert restore(client, exported.read_bytes()).status_code == 200
        _enter_analysis_patches(stack)
        for job_id in order:
            response = client.post(f"/api/v1/jobs/{job_id}/analyze")
            assert response.status_code == 202, response.text
    winner = target.store.get(newer)
    assert winner is not None and winner.created_at == TAKEN
    assert target.store.get(older) is None
    assert target.store.analyses_by_record() == {"rec-1": newer}
    assert target.store.resolve_audio_path(newer, winner.audio_path).read_bytes() == b"\x01" * 1000
    assert [word.text for word in load_edited_transcript(target.store, newer).words] == [
        "hi",
        "there",
    ]


def test_legacy_installed_request_has_no_request_time_and_invalid_time_is_rejected(
    tmp_path, monkeypatch
):
    source = isolate(monkeypatch, tmp_path / "source")
    seed(source)
    with analysis_client(source.store, AnalysisExecutor()) as client:
        retry = client.post("/api/v1/sessions/session1/jobs").json()["job_id"]
        backup = client.get("/api/v1/backup").content

    def legacy(manifest):
        row = next(row for row in manifest["jobs"] if row["job"]["id"] == retry)
        del row["requested_at"]
        return row

    def invalid(manifest):
        legacy(manifest)["requested_at"] = "2026-02-31T00:00:00Z"

    target = isolate(monkeypatch, tmp_path / "target")
    with analysis_client(target.store) as client:
        assert restore(client, _rewrite(backup, invalid)).status_code == 422
        assert restore(client, _rewrite(backup, legacy)).status_code == 200
        assert "requested_at" not in target.store.get(retry).input
