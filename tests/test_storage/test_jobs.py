from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest

from vocal_analyzer.storage.jobs import (
    _HEADLINE_COLUMNS,
    Job,
    JobReadError,
    JobStore,
    UnsupportedSchemaVersionError,
)

_HEADLINE_RESULT = {
    "analysis": {"pitch": {"median": 187.5}},
    "metrics": [
        {"key": "f0", "value": 187.5},
        {"key": "formant_dispersion", "value": 1180.0},
        {"key": "pitch_expressiveness", "value": 4.25},
        {"key": "duration_seconds", "value": 12.5},
    ],
}
_EXPECTED_HEADLINES = {"f0": 187.5, "formant_dispersion": 1180.0, "pitch_expressiveness": 4.25}


def _done_session(
    store: JobStore,
    job_id: str,
    *,
    result: dict = _HEADLINE_RESULT,
    label: str = "voice.wav",
    created_at: str = "2026-01-01T00:00:00+00:00",
) -> Job:
    store.create(Job.new(id=job_id, input={}, label=label).with_updates(created_at=created_at))
    updated = store.update(job_id, status="done", phase="done", result=result)
    assert updated is not None
    return updated


def _headline_row(store: JobStore, job_id: str) -> sqlite3.Row:
    return (
        store._connect()
        .execute(
            """
        SELECT headline_f0, headline_formant_dispersion,
               headline_pitch_expressiveness, duration_seconds
        FROM jobs WHERE id = ?
        """,
            (job_id,),
        )
        .fetchone()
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
    assert store.resolve_audio_path(job.id, stored.audio_path) == audio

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


def test_list_session_headlines_reads_columns_without_blob_read(tmp_path: Path) -> None:
    """A backfilled row is served from the columns — no result.json read."""
    store = JobStore(tmp_path)
    _done_session(store, "session-1")
    # Removing the blob proves the listing never touches it for populated rows;
    # a fallback path would raise JobReadError on the missing result.json.
    (tmp_path / "jobs" / "session-1" / "result.json").unlink()

    sessions, cursor = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10
    )

    assert cursor is None
    assert len(sessions) == 1
    assert sessions[0].id == "session-1"
    assert sessions[0].headlines == _EXPECTED_HEADLINES
    assert sessions[0].duration_seconds == 12.5


def test_list_session_headlines_falls_back_to_blob_for_null_columns(tmp_path: Path) -> None:
    """A legacy row with NULL columns is served from the blob, identically."""
    store = JobStore(tmp_path)
    _done_session(store, "session-1")
    conn = store._connect()
    conn.execute(
        """
        UPDATE jobs SET headline_f0 = NULL, headline_formant_dispersion = NULL,
            headline_pitch_expressiveness = NULL, duration_seconds = NULL
        WHERE id = ?
        """,
        ("session-1",),
    )
    conn.commit()
    assert _headline_row(store, "session-1")["headline_f0"] is None

    sessions, _ = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10
    )

    # Byte-identical to the fast path: the blob fallback yields the same values.
    assert sessions[0].headlines == _EXPECTED_HEADLINES
    assert sessions[0].duration_seconds == 12.5


def test_ensure_schema_adds_columns_to_pre_change_db(tmp_path: Path) -> None:
    """Opening a jobs.db that predates the headline columns self-heals via ALTER.

    The pre-change job/result blobs are unchanged (SCHEMA_VERSION did not move),
    so they still read cleanly, and the listing falls back to the blob for the
    freshly-added, still-NULL columns.
    """
    store = JobStore(tmp_path)
    _done_session(store, "session-1")

    # Rebuild the jobs table without the headline columns to mimic the old
    # schema, then reopen so _ensure_schema re-adds them.
    conn = store._connect()
    conn.executescript(
        """
        CREATE TABLE jobs_legacy AS
            SELECT id, kind, status, phase, message, created_at, updated_at,
                   label, audio_path, filename, error_code, schema_version
            FROM jobs;
        DROP TABLE jobs;
        ALTER TABLE jobs_legacy RENAME TO jobs;
        """
    )
    conn.commit()
    legacy_columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
    assert not (set(_HEADLINE_COLUMNS) & legacy_columns)

    reopened = JobStore(tmp_path)
    upgraded_columns = {
        row["name"] for row in reopened._connect().execute("PRAGMA table_info(jobs)")
    }
    assert set(_HEADLINE_COLUMNS) <= upgraded_columns

    # The pre-existing blob still reads without a schema-version error.
    job = reopened.get("session-1")
    assert job is not None
    assert job.result == _HEADLINE_RESULT

    # And the upgraded, NULL-column row serves identical headlines via fallback.
    sessions, _ = reopened.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10
    )
    assert sessions[0].headlines == _EXPECTED_HEADLINES
    assert sessions[0].duration_seconds == 12.5


def test_list_session_headlines_reraises_fallback_read_errors_by_default(
    tmp_path: Path,
) -> None:
    """A NULL-column row with a corrupt blob re-raises (matching list())."""
    store = JobStore(tmp_path)
    _done_session(store, "session-1", result={"metrics": []})  # all-NULL -> fallback
    (tmp_path / "jobs" / "session-1" / "result.json").write_text("{not-json}\n")

    with pytest.raises(JobReadError, match="session-1"):
        store.list_session_headlines(kind="analyze", status="done", label_set=True, limit=10)


def test_list_session_headlines_can_skip_unreadable_fallback_rows(tmp_path: Path) -> None:
    """skip_read_errors=True drops the unreadable fallback row and keeps the rest."""
    store = JobStore(tmp_path)
    _done_session(store, "bad", result={"metrics": []})
    _done_session(store, "good", created_at="2026-01-02T00:00:00+00:00")
    (tmp_path / "jobs" / "bad" / "result.json").write_text("{not-json}\n")

    sessions, cursor = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10, skip_read_errors=True
    )

    assert [s.id for s in sessions] == ["good"]
    assert cursor is None


def test_list_session_headlines_serves_metric_less_sessions_via_fallback(
    tmp_path: Path,
) -> None:
    """A done session whose result has no headline metrics lists with empty
    headlines and no duration — identical to the pre-denormalization listing.

    Its columns are legitimately all-NULL (indistinguishable from an
    un-backfilled row), so it permanently uses the blob fallback; that path
    therefore still needs the blob, unlike backfilled rows.
    """
    store = JobStore(tmp_path)
    _done_session(store, "session-1", result={"analysis": {"pitch": {}}, "metrics": []})

    sessions, _ = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10
    )

    assert len(sessions) == 1
    assert sessions[0].headlines == {}
    assert sessions[0].duration_seconds is None


def test_list_session_headlines_preserves_zero_values(tmp_path: Path) -> None:
    """A legitimate 0.0 headline value (e.g. monotone expressiveness) survives
    the column round-trip — the presence checks must be None-based, not truthy."""
    store = JobStore(tmp_path)
    _done_session(
        store,
        "session-1",
        result={
            "metrics": [
                {"key": "f0", "value": 187.5},
                {"key": "pitch_expressiveness", "value": 0.0},
                {"key": "duration_seconds", "value": 12.5},
            ]
        },
    )

    sessions, _ = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10
    )

    assert sessions[0].headlines == {"f0": 187.5, "pitch_expressiveness": 0.0}
    assert sessions[0].duration_seconds == 12.5


def test_list_session_headlines_omits_orphaned_index_rows(tmp_path: Path) -> None:
    """An index row whose job dir is gone is omitted, matching the old get() path.

    The pre-denormalization listing dropped rows whose blob was missing (crash
    between row and blob writes, partial delete); the column fast path must not
    resurrect them as phantom sessions that 404 on open.
    """
    store = JobStore(tmp_path)
    _done_session(store, "kept")
    _done_session(store, "orphaned", created_at="2026-01-02T00:00:00+00:00")
    shutil.rmtree(tmp_path / "jobs" / "orphaned")

    sessions, _ = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=10
    )

    assert [s.id for s in sessions] == ["kept"]


def test_list_session_headlines_paginates_with_cursor(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    for idx in range(3):
        _done_session(
            store,
            f"session-{idx}",
            label=f"session-{idx}.wav",
            created_at=f"2026-01-0{idx + 1}T00:00:00+00:00",
        )

    first, cursor = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=2
    )
    second, next_cursor = store.list_session_headlines(
        kind="analyze", status="done", label_set=True, limit=2, cursor=cursor
    )

    assert [s.id for s in first] == ["session-2", "session-1"]
    assert [s.id for s in second] == ["session-0"]
    assert next_cursor is None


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


def test_list_active_returns_only_non_terminal_rows_without_blob_reads(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="queued1", input={}))
    store.create(Job.new(id="analyzing1", input={}).with_updates(status="analyzing"))
    store.create(Job.new(id="held1", input={}).with_updates(status="held", phase="held"))
    _done_session(store, "done1")
    store.create(Job.new(id="err1", input={}).with_updates(status="error", phase="error"))

    # A corrupt blob on a completed job must not affect the scan: list_active is
    # a pure index read and never opens result.json.
    (tmp_path / "jobs" / "done1" / "result.json").write_text("{not-json}\n")

    active = store.list_active(kind="analyze")

    assert {row.id for row in active} == {"queued1", "analyzing1", "held1"}
    assert {row.status for row in active} == {"queued", "analyzing", "held"}
    assert all(isinstance(row.updated_at, str) for row in active)


def test_list_by_status_returns_only_matching_rows_without_blob_reads(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="queued1", input={}))
    store.create(Job.new(id="err1", input={}).with_updates(status="error", phase="error"))
    store.create(Job.new(id="err2", input={}).with_updates(status="error", phase="error"))
    _done_session(store, "done1")

    errored = store.list_by_status("error", kind="analyze")

    assert {row.id for row in errored} == {"err1", "err2"}
    assert {row.status for row in errored} == {"error"}
    assert all(isinstance(row.updated_at, str) for row in errored)


def test_delete_if_status_never_touches_the_directory_on_a_status_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pre-check gates the rmtree: a job that already left the expected
    status keeps its directory (a queued analysis must not lose its audio)."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="q1", input={}))  # queued

    def boom(path: object, *args: object, **kwargs: object) -> None:
        raise AssertionError("rmtree must not run on a status mismatch")

    monkeypatch.setattr("vocal_analyzer.storage.jobs.shutil.rmtree", boom)
    assert store.delete_if_status("q1", "error") is False
    assert (tmp_path / "jobs" / "q1").exists()


def test_delete_defers_failed_artifact_cleanup_to_the_orphan_sweep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed rmtree leaves renamed trash that the sweep reclaims."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="saved1", input={}))
    job_dir = tmp_path / "jobs" / "saved1"
    real_rmtree = shutil.rmtree

    def boom(*_args: object, **_kwargs: object) -> None:
        raise OSError("simulated EBUSY")

    monkeypatch.setattr("vocal_analyzer.storage.jobs.shutil.rmtree", boom)

    assert store.delete("saved1") is True

    # The logical delete committed; the artifacts were moved aside as trash
    # (never left at the live path, where a same-id create could claim them).
    assert store.get("saved1") is None
    assert not job_dir.exists()
    trash = [p for p in (tmp_path / "jobs").iterdir() if ".deleting-" in p.name]
    assert len(trash) == 1

    monkeypatch.setattr("vocal_analyzer.storage.jobs.shutil.rmtree", real_rmtree)
    store.sweep_orphan_job_dirs()
    assert [p for p in (tmp_path / "jobs").iterdir() if ".deleting-" in p.name] == []


def test_delete_leaves_the_job_intact_when_the_database_commit_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="saved-db-failure", input={}))
    real_transaction = store._transaction

    @contextmanager
    def failing_transaction():
        with real_transaction() as conn:
            yield conn
            raise sqlite3.OperationalError("simulated commit failure")

    monkeypatch.setattr(store, "_transaction", failing_transaction)

    with pytest.raises(sqlite3.OperationalError, match="commit failure"):
        store.delete("saved-db-failure")

    assert store.get("saved-db-failure") is not None
    assert (tmp_path / "jobs" / "saved-db-failure" / "job.json").exists()


def test_delete_never_removes_artifacts_for_a_missing_row(tmp_path: Path) -> None:
    """An orphan directory must survive delete(): rowcount 0 means this call
    deleted nothing, and destroying crash residue is the sweep's decision."""
    store = JobStore(tmp_path)
    orphan = tmp_path / "jobs" / "orphan1"
    orphan.mkdir()
    (orphan / "audio.wav").write_bytes(b"RIFF")

    assert store.delete("orphan1") is False

    assert (orphan / "audio.wav").exists()


def test_sweep_reclaims_marked_orphan_dirs_and_keeps_live_jobs(tmp_path: Path) -> None:
    """The .delete-intent marker (touched by delete() before its row commit)
    is the orphan evidence: a marked rowless dir is the crash window between
    commit and rename, and gets reclaimed."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="live1", input={}))
    orphan = tmp_path / "jobs" / "orphan1"
    orphan.mkdir()
    (orphan / "job.json").write_text("{}")
    (orphan / "audio.wav").write_bytes(b"RIFF")
    (orphan / ".delete-intent").touch()

    store.sweep_orphan_job_dirs()

    assert not orphan.exists()
    assert (tmp_path / "jobs" / "live1" / "job.json").exists()
    assert store.get("live1") is not None


def test_sweep_never_touches_unmarked_rowless_dirs(tmp_path: Path) -> None:
    """No marker, no reclaim — regardless of how directory and row counts
    compare. This is what makes a lost jobs.db safe: N old blobs vs N (or
    more) new rows survives every sweep until migrate --rebuild-index."""
    store = JobStore(tmp_path)
    for job_id in ("old0", "old1"):
        store.create(Job.new(id=job_id, input={}))
    del store
    (tmp_path / "jobs.db").unlink()

    reopened = JobStore(tmp_path)
    # Recreate exactly as many rows as there are stranded blobs — the
    # equality boundary that defeated count-based refusal heuristics.
    for job_id in ("fresh0", "fresh1"):
        reopened.create(Job.new(id=job_id, input={}))
    reopened.sweep_orphan_job_dirs()

    for job_id in ("old0", "old1"):
        assert (tmp_path / "jobs" / job_id / "job.json").exists(), job_id


def test_sweep_ignores_an_in_flight_upload_directory(tmp_path: Path) -> None:
    """Upload/rerun/realtime callers mkdir and stream audio BEFORE create()
    commits blob+row. A rowless directory without job.json is such an
    in-flight upload — sweeping it would destroy the recording mid-upload."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="live1", input={}))
    in_flight = tmp_path / "jobs" / "uploading1"
    in_flight.mkdir()
    (in_flight / "audio.wav").write_bytes(b"RIFF" + b"\x00" * 64)

    store.sweep_orphan_job_dirs()

    assert (in_flight / "audio.wav").exists()


def test_sweep_defers_legacy_queue_reclaim_on_an_empty_index(
    tmp_path: Path,
) -> None:
    """Legacy-tombstone restore decisions need index rows; with none (a lost
    jobs.db, even when the queue holds the ONLY artifacts), the queue is
    left untouched rather than treated as committed deletes."""
    from base64 import urlsafe_b64encode

    store = JobStore(tmp_path)
    legacy = tmp_path / "jobs" / ".delete-tombstones"
    legacy.mkdir()
    encoded = urlsafe_b64encode(b"interrupted1").decode("ascii").rstrip("=")
    entry = legacy / f"v1-{'0' * 32}-{encoded}"
    entry.mkdir()
    (entry / "job.json").write_text("{}")

    store.sweep_orphan_job_dirs()

    assert (entry / "job.json").exists()


def test_failed_or_mismatched_deletes_leave_no_intent_marker(tmp_path: Path) -> None:
    """An aborted delete must not pre-doom a live job: the marker written
    before the row transaction is cleared on the no-row and status-mismatch
    paths, so a later index loss cannot make the sweep eat the survivor."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="held1", input={}))  # queued

    assert store.delete_if_status("held1", "error") is False
    assert not (tmp_path / "jobs" / "held1" / ".delete-intent").exists()

    assert store.delete("no-such-job") is False


def test_sweep_never_mistakes_a_live_job_for_trash(tmp_path: Path) -> None:
    """A caller-provided id containing the trash infix (possible via migrate,
    which preserves history ids) must not be reclaimed as trash while its
    row lives."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="legit.deleting-user", input={}))

    store.sweep_orphan_job_dirs()

    assert store.get("legit.deleting-user") is not None
    assert (tmp_path / "jobs" / "legit.deleting-user" / "job.json").exists()


def test_legacy_tombstone_names_require_a_hex_nonce(tmp_path: Path) -> None:
    """Only names the old code could have produced decode: a 32-char
    non-hex token is not a tombstone and must never be 'restored' as a
    live job's directory."""
    import shutil as shutil_module
    from base64 import urlsafe_b64encode

    store = JobStore(tmp_path)
    store.create(Job.new(id="target1", input={}))
    # The row survives but the live dir is gone — the exact shape in which a
    # DECODED entry would be restored onto target1's path.
    shutil_module.rmtree(tmp_path / "jobs" / "target1")
    legacy = tmp_path / "jobs" / ".delete-tombstones"
    legacy.mkdir()
    encoded = urlsafe_b64encode(b"target1").decode("ascii").rstrip("=")
    impostor = legacy / f"v1-{'z' * 32}-{encoded}"
    impostor.mkdir()
    (impostor / "job.json").write_text("{}")

    store.sweep_orphan_job_dirs()

    assert not legacy.exists()
    assert not (tmp_path / "jobs" / "target1").exists()


def test_removed_dir_is_handed_back_when_the_id_is_recreated(tmp_path: Path) -> None:
    """The rename-then-recheck guard: if a create re-claimed the id between
    a committed row delete and the deferred cleanup, the directory goes back
    to the live job instead of being destroyed."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="dup1", input={}))
    audio = tmp_path / "jobs" / "dup1" / "audio.wav"
    audio.write_bytes(b"RIFF")

    # By the time _remove_job_dir runs, the row exists again (recreated).
    store._remove_job_dir(tmp_path / "jobs" / "dup1")

    assert store.get("dup1") is not None
    assert audio.read_bytes() == b"RIFF"
    assert [p for p in (tmp_path / "jobs").iterdir() if ".deleting-" in p.name] == []


def test_sweep_restores_a_legacy_tombstone_whose_delete_never_committed(
    tmp_path: Path,
) -> None:
    """Upgrade migration: an entry in the retired .delete-tombstones queue
    whose row still exists is an interrupted pre-upgrade delete holding the
    only copy of the audio — it must be renamed back, not destroyed."""
    from base64 import urlsafe_b64encode

    store = JobStore(tmp_path)
    store.create(Job.new(id="interrupted1", input={}))
    job_dir = tmp_path / "jobs" / "interrupted1"
    legacy = tmp_path / "jobs" / ".delete-tombstones"
    legacy.mkdir()
    encoded = urlsafe_b64encode(b"interrupted1").decode("ascii").rstrip("=")
    tombstone = legacy / f"v1-{'0' * 32}-{encoded}"
    job_dir.rename(tombstone)

    store.sweep_orphan_job_dirs()

    assert store.get("interrupted1") is not None
    assert (job_dir / "job.json").exists()
    assert not legacy.exists()


def test_sweep_reclaims_the_legacy_tombstone_queue(tmp_path: Path) -> None:
    """Entries for deletes that committed (no row) and unrecognized names
    are removed with the retired queue itself."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="live1", input={}))
    legacy = tmp_path / "jobs" / ".delete-tombstones"
    legacy.mkdir()
    from base64 import urlsafe_b64encode

    committed = urlsafe_b64encode(b"gone1").decode("ascii").rstrip("=")
    (legacy / f"v1-{'1' * 32}-{committed}").mkdir()
    (legacy / "v1-deadbeef-abc").mkdir()  # unrecognized: short nonce

    store.sweep_orphan_job_dirs()

    assert not legacy.exists()
    assert store.get("live1") is not None


def test_update_cannot_resurrect_a_deleted_job(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="gone1", input={}))
    assert store.delete("gone1") is True

    assert store.update("gone1", status="done", phase="done") is None

    assert store.get("gone1") is None
    assert not (tmp_path / "jobs" / "gone1").exists()


def test_successful_retry_transition_keeps_audio_from_concurrent_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = JobStore(tmp_path)
    audio = store.artifact_path("retry-race", "voice.wav")
    store.create(
        Job.new(id="retry-race", input={}, audio_path=str(audio)).with_updates(
            status="error", phase="error"
        )
    )
    audio.write_bytes(b"RIFF")
    real_transaction = store._transaction
    transition_started = threading.Event()
    release_transition = threading.Event()
    delete_finished = threading.Event()
    transitioned: list[Job | None] = []
    deleted: list[bool] = []

    @contextmanager
    def paused_transaction():
        with real_transaction() as conn:
            transition_started.set()
            if not release_transition.wait(2):
                raise AssertionError("test did not release the retry transition")
            yield conn

    monkeypatch.setattr(store, "_transaction", paused_transaction)

    def run_transition() -> None:
        transitioned.append(
            store.transition(
                "retry-race", from_status="error", status="queued", phase="queued"
            )
        )

    def run_delete() -> None:
        deleted.append(store.delete_if_status("retry-race", "error"))
        delete_finished.set()

    transition_thread = threading.Thread(target=run_transition)
    transition_thread.start()
    assert transition_started.wait(1)
    delete_thread = threading.Thread(target=run_delete)
    delete_thread.start()

    release_transition.set()
    transition_thread.join(timeout=2)
    delete_thread.join(timeout=2)

    assert transitioned and transitioned[0] is not None
    assert transitioned[0].status == "queued"
    assert deleted == [False]
    assert audio.read_bytes() == b"RIFF"
    assert store.get("retry-race").status == "queued"


def test_write_blob_leaves_no_tmp_when_replace_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M6: a failed rename during the result/job write must not strand a .tmp."""
    import vocal_analyzer.storage.atomic as atomic_module

    store = JobStore(tmp_path)
    store.create(Job.new(id="job1", input={}))

    def raise_os_error(_src: object, _dst: object) -> None:
        raise OSError("simulated rename failure")

    monkeypatch.setattr(atomic_module.os, "replace", raise_os_error)

    with pytest.raises(OSError, match="simulated rename failure"):
        store.update("job1", status="done", phase="done", result={"analysis": {}})

    job_dir = tmp_path / "jobs" / "job1"
    leftovers = sorted(p.name for p in job_dir.iterdir() if p.name.endswith(".tmp"))
    assert leftovers == [], f"unexpected tmp files left after failed write: {leftovers}"


def test_sweep_quietly_removes_an_empty_legacy_queue(tmp_path: Path) -> None:
    """Every upgrader from main has an empty .delete-tombstones dir (its
    __init__ created one unconditionally); removing it needs no restore
    decisions and must not log lost-index errors forever on empty stores."""
    store = JobStore(tmp_path)
    (tmp_path / "jobs" / ".delete-tombstones").mkdir()

    store.sweep_orphan_job_dirs()

    assert not (tmp_path / "jobs" / ".delete-tombstones").exists()


def test_sweep_reclaims_stale_legacy_session_trash(tmp_path: Path) -> None:
    """A migrated session's sessions/<id> directory is moved aside on delete;
    trash left by a crash before its rmtree is reclaimed like jobs/ trash."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="kept1", input={}))
    kept_audio = tmp_path / "sessions" / "kept1" / "audio.wav"
    kept_audio.parent.mkdir(parents=True)
    kept_audio.write_bytes(b"RIFF")
    trash = tmp_path / "sessions" / "gone1.deleting-0123abcd"
    trash.mkdir()
    (trash / "audio.wav").write_bytes(b"RIFF")

    store.sweep_orphan_job_dirs()

    assert not trash.exists()
    assert kept_audio.read_bytes() == b"RIFF"


def test_sweep_collects_receipts_of_rejected_uploads(tmp_path: Path) -> None:
    """A rejected upload is created and deleted at once; its receipt guards
    nothing once the job directory is gone, so the sweep removes it."""
    store = JobStore(tmp_path)
    for job_id in ("rejected1", "rejected2"):
        store.create(Job.new(id=job_id, input={}))
        assert store.delete(job_id) is True

    store.sweep_orphan_job_dirs()

    assert list((tmp_path / "deleted-jobs").iterdir()) == []


def test_sweep_keeps_receipts_that_stop_a_rebuild_resurrecting_deleted_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A receipt stays while migrate --rebuild-index could still re-index the
    id: from a job.json left on disk, or from a history.json row."""
    from vocal_analyzer.cli.migrate_cmd import migrate_storage

    history_path = tmp_path / "history.json"
    history_path.write_text(json.dumps([{"id": "legacy1", "timestamp": "2026-01-01"}]))
    store = JobStore(tmp_path)
    store.create(Job.new(id="legacy1", input={}))
    assert store.delete("legacy1") is True
    store.create(Job.new(id="stranded1", input={}))
    # A delete whose intent marker and rename both failed: the row and its
    # receipt committed, the unmarked job directory stayed behind.
    monkeypatch.setattr(store, "_mark_delete_intent", lambda _job_dir: None)
    monkeypatch.setattr(store, "_remove_job_dir", lambda _job_dir: None)
    assert store.delete("stranded1") is True

    store.sweep_orphan_job_dirs()
    del store
    summary = migrate_storage(
        history_path=history_path,
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert summary.errors == ()
    assert summary.jobs_indexed == 0
    rebuilt = JobStore(tmp_path)
    assert rebuilt.get("legacy1") is None
    assert rebuilt.get("stranded1") is None


def test_session_headlines_preserve_method_version(tmp_path):
    store = JobStore(tmp_path)
    job = store.create(Job.new(id="methods", input={}, label="Methods"))
    version = {"corrected_h1_h2_db": "2"}
    result = {**_HEADLINE_RESULT, "analysis": {"analysis_method_version": version}}
    store.update(job.id, status="done", phase="done", result=result)
    sessions, _ = store.list_session_headlines(kind="analyze", status="done", label_set=True)
    assert sessions[0].analysis_method_version == version
    assert store.get(job.id).result["analysis"]["analysis_method_version"] == version
    assert JobStore(tmp_path).list_session_headlines(
        kind="analyze", status="done", label_set=True
    )[0][0].analysis_method_version == version


def test_create_collision_preserves_all_original_artifacts(tmp_path):
    store = JobStore(tmp_path)
    job = _done_session(store, "collision")
    audio = store.artifact_path(job.id, "voice.wav")
    audio.write_bytes(b"original audio")
    before = {p.name: p.read_bytes() for p in audio.parent.iterdir()}
    with pytest.raises(sqlite3.IntegrityError):
        store.create(Job.new(id=job.id).with_updates(result={"replacement": True}))
    assert store.get(job.id).label == job.label
    assert before == {p.name: p.read_bytes() for p in audio.parent.iterdir()}


def test_job_ids_use_full_uuid():
    import uuid
    job = Job.new()
    assert len(job.id) == 32
    assert uuid.UUID(hex=job.id).hex == job.id


def test_reads_do_not_wait_on_a_held_write_transaction(tmp_path: Path) -> None:
    """A reader must not need SQLite's writer reservation.

    A single held write transaction would otherwise stall every read past
    busy_timeout and raise "database is locked".
    """
    store = JobStore(tmp_path)
    _done_session(store, "readable")
    writer = sqlite3.connect(tmp_path / "jobs.db")
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("UPDATE jobs SET message = ? WHERE id = ?", ("in flight", "readable"))
    try:
        assert store.get("readable").label == "voice.wav"
        assert [job.id for job in store.list()[0]] == ["readable"]
    finally:
        writer.rollback()
        writer.close()
