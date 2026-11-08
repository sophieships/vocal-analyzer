"""Job deletion, artifact reclamation, and concurrent recreation."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest

from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore


def test_delete_if_status_never_touches_the_directory_on_a_status_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pre-check gates the rmtree: a job that already left the expected
    status keeps its directory (a queued analysis must not lose its audio)."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="q1", input={}))  # queued

    def boom(path: object, *args: object, **kwargs: object) -> None:
        raise AssertionError("rmtree must not run on a status mismatch")

    monkeypatch.setattr("shutil.rmtree", boom)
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

    monkeypatch.setattr("shutil.rmtree", boom)

    assert store.delete("saved1") is True

    # The logical delete committed; the artifacts were moved aside as trash
    # (never left at the live path, where a same-id create could claim them).
    assert store.get("saved1") is None
    assert not job_dir.exists()
    trash = [p for p in (tmp_path / "jobs").iterdir() if ".deleting-" in p.name]
    assert len(trash) == 1

    monkeypatch.setattr("shutil.rmtree", real_rmtree)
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

    assert store.update("gone1", label="Renamed") is None
    assert store.advance("gone1", expect=("queued", 0), to="analyzing") is None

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
            store.advance("retry-race", expect=("error", 0), to="queued", bump_attempt=True)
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
    """A receipt stays while migrate --rebuild-index could re-index the id from
    a job.json left on disk; deletes drop history.json rows."""
    from vocal_analyzer.cli.migrate_cmd import migrate_storage

    history_path = tmp_path / "history.json"
    history_path.write_text(json.dumps([{"id": "legacy1", "timestamp": "2026-01-01"}]))
    store = JobStore(tmp_path)
    store.create(Job.new(id="legacy1", input={}))
    assert store.delete("legacy1") is True
    store.create(Job.new(id="stranded1", input={}))
    # A delete whose intent marker and rename both failed: the row and its
    # receipt committed, the unmarked job directory stayed behind.
    monkeypatch.setattr(
        "vocal_analyzer.storage.job_storage.mark_delete_intent", lambda _job_dir: None
    )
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
