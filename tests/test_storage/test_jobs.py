from __future__ import annotations

import json
import multiprocessing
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


def _hold_staged_delete_in_process(root: str, job_id: str, staged, release) -> None:
    store = JobStore(Path(root))
    job_dir = store._job_dir(job_id)
    tombstone = store._new_delete_tombstone(job_id)
    with store._transaction() as conn:
        job_dir.rename(tombstone)
        staged.set()
        if not release.wait(10):
            raise RuntimeError("timed out waiting to commit staged delete")
        conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))


def _open_store_and_reconcile_in_process(root: str, finished) -> None:
    JobStore(Path(root))
    finished.set()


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


def test_fresh_db_has_headline_columns(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    columns = {row["name"] for row in store._connect().execute("PRAGMA table_info(jobs)")}
    assert set(_HEADLINE_COLUMNS) <= columns


def test_write_populates_headline_columns_from_result(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    _done_session(store, "session-1")

    row = _headline_row(store, "session-1")
    assert row["headline_f0"] == 187.5
    assert row["headline_formant_dispersion"] == 1180.0
    assert row["headline_pitch_expressiveness"] == 4.25
    assert row["duration_seconds"] == 12.5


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


def test_headline_keys_single_source_of_truth() -> None:
    """web.api's headline keys are the storage tuple, not a divergent copy."""
    from vocal_analyzer.storage.jobs import SESSION_HEADLINE_KEYS
    from vocal_analyzer.web.sessions_api import _HEADLINE_METRIC_KEYS as API_HEADLINE_KEYS

    assert API_HEADLINE_KEYS is SESSION_HEADLINE_KEYS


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


def test_delete_if_status_defers_failed_physical_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed rmtree remains discoverable in the private cleanup queue."""
    import shutil as shutil_module

    store = JobStore(tmp_path)
    store.create(Job.new(id="err1", input={}).with_updates(status="error", phase="error"))
    job_dir = tmp_path / "jobs" / "err1"
    assert job_dir.exists()
    # Capture BEFORE patching: jobs.py does a plain `import shutil`, so the
    # setattr below mutates the global shutil module, not a jobs-local alias.
    real_rmtree = shutil_module.rmtree

    def boom(path: object, *args: object, **kwargs: object) -> None:
        raise OSError("simulated EBUSY")

    monkeypatch.setattr("vocal_analyzer.storage.jobs.shutil.rmtree", boom)
    assert store.delete_if_status("err1", "error") is True

    assert store.list_by_status("error") == []
    assert not job_dir.exists()
    assert len(list(store.delete_tombstones_dir.iterdir())) == 1

    # A later maintenance pass finishes the physical deletion.
    monkeypatch.setattr("vocal_analyzer.storage.jobs.shutil.rmtree", real_rmtree)
    store.cleanup_delete_tombstones()
    assert list(store.delete_tombstones_dir.iterdir()) == []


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


def test_delete_defers_artifact_cleanup_after_logical_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="saved1", input={}))
    real_rmtree = shutil.rmtree

    def boom(*_args: object, **_kwargs: object) -> None:
        raise OSError("simulated EBUSY")

    monkeypatch.setattr("vocal_analyzer.storage.jobs.shutil.rmtree", boom)

    assert store.delete("saved1") is True

    assert store.get("saved1") is None
    assert not (tmp_path / "jobs" / "saved1").exists()
    tombstones = list(store.delete_tombstones_dir.iterdir())
    assert len(tombstones) == 1
    assert store.delete_tombstones_dir.stat().st_mode & 0o077 == 0

    monkeypatch.setattr("vocal_analyzer.storage.jobs.shutil.rmtree", real_rmtree)
    store.cleanup_delete_tombstones()
    assert list(store.delete_tombstones_dir.iterdir()) == []


def test_delete_restores_artifacts_when_database_commit_fails(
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
    assert list(store.delete_tombstones_dir.iterdir()) == []


def test_startup_restores_a_tombstone_when_delete_never_committed(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="interrupted-before-commit", input={}))
    job_dir = store._job_dir("interrupted-before-commit")
    tombstone = store._new_delete_tombstone("interrupted-before-commit")
    job_dir.rename(tombstone)

    reopened = JobStore(tmp_path)

    assert reopened.get("interrupted-before-commit") is not None
    assert job_dir.exists()
    assert list(reopened.delete_tombstones_dir.iterdir()) == []


def test_startup_removes_a_tombstone_when_delete_committed(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="interrupted-after-commit", input={}))
    job_dir = store._job_dir("interrupted-after-commit")
    tombstone = store._new_delete_tombstone("interrupted-after-commit")
    job_dir.rename(tombstone)
    with store._transaction() as conn:
        conn.execute("DELETE FROM jobs WHERE id = ?", ("interrupted-after-commit",))

    reopened = JobStore(tmp_path)

    assert reopened.get("interrupted-after-commit") is None
    assert not job_dir.exists()
    assert list(reopened.delete_tombstones_dir.iterdir()) == []


def test_concurrent_cleanup_cannot_consume_an_active_delete_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="concurrent-delete", input={}))
    real_transaction = store._transaction
    staged = threading.Event()
    release = threading.Event()
    cleanup_finished = threading.Event()
    errors: list[BaseException] = []

    @contextmanager
    def paused_transaction():
        with real_transaction() as conn:
            staged.set()
            if not release.wait(2):
                raise AssertionError("test did not release the staged delete")
            yield conn

    monkeypatch.setattr(store, "_transaction", paused_transaction)

    def run_delete() -> None:
        try:
            store.delete("concurrent-delete")
        except BaseException as exc:  # pragma: no cover - asserted below
            errors.append(exc)

    def run_cleanup() -> None:
        try:
            store.cleanup_delete_tombstones()
        except BaseException as exc:  # pragma: no cover - asserted below
            errors.append(exc)
        finally:
            cleanup_finished.set()

    delete_thread = threading.Thread(target=run_delete)
    delete_thread.start()
    assert staged.wait(1)
    cleanup_thread = threading.Thread(target=run_cleanup)
    cleanup_thread.start()

    assert not cleanup_finished.wait(0.1)
    release.set()
    delete_thread.join(timeout=2)
    cleanup_thread.join(timeout=2)

    assert not delete_thread.is_alive()
    assert not cleanup_thread.is_alive()
    assert errors == []
    assert store.get("concurrent-delete") is None
    assert list(store.delete_tombstones_dir.iterdir()) == []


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

    assert not delete_finished.wait(0.1)
    release_transition.set()
    transition_thread.join(timeout=2)
    delete_thread.join(timeout=2)

    assert transitioned and transitioned[0] is not None
    assert transitioned[0].status == "queued"
    assert deleted == [False]
    assert audio.read_bytes() == b"RIFF"
    assert store.get("retry-race").status == "queued"


def test_separate_process_cannot_reconcile_an_active_delete_stage(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="cross-process-delete", input={}))
    context = multiprocessing.get_context("spawn")
    staged = context.Event()
    release = context.Event()
    cleanup_finished = context.Event()
    deleting = context.Process(
        target=_hold_staged_delete_in_process,
        args=(str(tmp_path), "cross-process-delete", staged, release),
    )
    deleting.start()
    assert staged.wait(10)
    reconciling = context.Process(
        target=_open_store_and_reconcile_in_process,
        args=(str(tmp_path), cleanup_finished),
    )
    reconciling.start()

    assert not cleanup_finished.wait(0.2)
    release.set()
    deleting.join(timeout=10)
    reconciling.join(timeout=10)

    assert deleting.exitcode == 0
    assert reconciling.exitcode == 0
    assert cleanup_finished.is_set()
    reopened = JobStore(tmp_path)
    assert reopened.get("cross-process-delete") is None
    assert not reopened._job_dir("cross-process-delete").exists()
    assert list(reopened.delete_tombstones_dir.iterdir()) == []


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
