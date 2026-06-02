from __future__ import annotations

import json
from pathlib import Path

import pytest

from vocal_analyzer.storage.jobs import (
    Job,
    JobReadError,
    JobStore,
    UnsupportedSchemaVersionError,
)


def test_job_store_create_update_get_and_delete(tmp_path: Path) -> None:
    audio = tmp_path / "voice.wav"
    audio.write_bytes(b"RIFF")
    store = JobStore(tmp_path)
    job = Job.new(input={"model": "base"}, audio_path=str(audio), filename="voice.wav")

    store.create(job)
    stored = store.get(job.id)

    assert stored is not None
    assert stored.status == "queued"
    assert stored.input == {"model": "base"}
    assert store.audio_path(job.id) == audio

    updated = store.update(
        job.id,
        status="done",
        phase="done",
        message="Complete",
        result={"analysis": {"pitch": {"median": 120.0}}},
        label="voice.wav",
    )

    assert updated is not None
    assert updated.status == "done"
    assert store.get(job.id).result == {"analysis": {"pitch": {"median": 120.0}}}
    job_payload = json.loads((tmp_path / "jobs" / job.id / "job.json").read_text())
    result_payload = json.loads((tmp_path / "jobs" / job.id / "result.json").read_text())
    assert job_payload["result_path"] == "result.json"
    assert "result" not in job_payload
    assert result_payload["schema_version"] == "2"
    assert result_payload["analysis"]["pitch"]["median"] == 120.0

    assert store.delete(job.id) is True
    assert store.get(job.id) is None
    assert store.delete(job.id) is False


def test_job_store_lists_sessions_with_cursor(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    created: list[Job] = []
    for idx in range(3):
        job = Job.new(input={"idx": idx}, label=f"session-{idx}.wav")
        job = job.with_updates(
            status="done",
            phase="done",
            created_at=f"2026-01-0{idx + 1}T00:00:00+00:00",
        )
        created.append(store.create(job))

    first, cursor = store.list(kind="analyze", status="done", label_set=True, limit=2)
    second, next_cursor = store.list(
        kind="analyze",
        status="done",
        label_set=True,
        limit=2,
        cursor=cursor,
    )

    assert [job.id for job in first] == [created[2].id, created[1].id]
    assert [job.id for job in second] == [created[0].id]
    assert next_cursor is None


def test_job_store_rejects_unknown_schema_version(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    job = store.create(Job.new(input={}))
    path = tmp_path / "jobs" / job.id / "job.json"
    payload = path.read_text().replace('"schema_version": "2"', '"schema_version": "99"')
    path.write_text(payload)

    with pytest.raises(UnsupportedSchemaVersionError):
        store.get(job.id)


def test_job_store_wraps_malformed_job_json(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    job = store.create(Job.new(input={}))
    (tmp_path / "jobs" / job.id / "job.json").write_text("{not-json}\n")

    with pytest.raises(JobReadError, match=job.id):
        store.get(job.id)


def test_job_read_error_is_oserror_for_legacy_handlers() -> None:
    assert issubclass(JobReadError, OSError)


def test_job_store_wraps_malformed_result_json(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    job = store.create(Job.new(input={}))
    store.update(job.id, status="done", phase="done", result={"analysis": {}})
    (tmp_path / "jobs" / job.id / "result.json").write_text("{not-json}\n")

    with pytest.raises(JobReadError, match=job.id):
        store.get(job.id)


def test_job_store_list_can_skip_unreadable_jobs(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    bad = store.create(Job.new(id="bad", input={}))
    good = store.create(Job.new(id="good", input={}))
    store.update(bad.id, status="done", phase="done", result={"analysis": {}})
    store.update(good.id, status="done", phase="done", result={"analysis": {}})
    (tmp_path / "jobs" / bad.id / "result.json").write_text("{not-json}\n")

    jobs, cursor = store.list(status="done", limit=10, skip_read_errors=True)

    assert [job.id for job in jobs] == ["good"]
    assert cursor is None


def test_job_store_list_can_skip_unsupported_schema_jobs(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    stale = store.create(Job.new(id="stale", input={}))
    good = store.create(Job.new(id="good", input={}))
    store.update(stale.id, status="done", phase="done", result={"analysis": {}})
    store.update(good.id, status="done", phase="done", result={"analysis": {}})
    stale_path = tmp_path / "jobs" / stale.id / "job.json"
    stale_path.write_text(
        stale_path.read_text().replace('"schema_version": "2"', '"schema_version": "99"')
    )

    # Schema-stale jobs are unreadable into the current schema and must be skipped
    # by the same opt-in that skips corrupt blobs, not crash the whole listing.
    with pytest.raises(UnsupportedSchemaVersionError):
        store.list(status="done", limit=10)

    jobs, cursor = store.list(status="done", limit=10, skip_read_errors=True)

    assert [job.id for job in jobs] == ["good"]
    assert cursor is None
