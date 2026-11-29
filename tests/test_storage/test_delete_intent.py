"""Delete-intent marker behavior: what a delete leaves for the orphan sweep."""

from __future__ import annotations

import shutil
from functools import partial
from pathlib import Path

import pytest

from vocal_analyzer.storage.delete_intent import DeleteIntentError
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore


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


def test_failed_or_mismatched_deletes_leave_no_intent_marker(tmp_path: Path) -> None:
    """An aborted delete must not pre-doom a live job: the marker written
    before the row transaction is cleared on the no-row and status-mismatch
    paths, so a later index loss cannot make the sweep eat the survivor."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="held1", input={}))  # queued

    assert store.delete_if_status("held1", "error") is False
    assert not (tmp_path / "jobs" / "held1" / ".delete-intent").exists()

    assert store.delete("no-such-job") is False


def _fail_marker_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every ``.delete-intent`` touch fail as on a full disk."""
    real_touch = Path.touch

    def touch(self: Path, *args: object, **kwargs: object) -> None:
        if self.name == ".delete-intent":
            raise OSError(28, "No space left on device")
        real_touch(self, *args, **kwargs)

    monkeypatch.setattr(Path, "touch", touch)


@pytest.mark.parametrize("operation", ["delete", "delete_if_status"])
def test_delete_fails_and_keeps_the_job_when_the_intent_marker_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """A delete that cannot leave its marker could strand rowless audio no
    sweep may reclaim, so it aborts before the row commit (#1005)."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="saved1", input={}).with_updates(status="error"))
    job_dir = tmp_path / "jobs" / "saved1"
    (job_dir / "audio.wav").write_bytes(b"RIFF")
    _fail_marker_writes(monkeypatch)

    delete = (
        store.delete if operation == "delete" else partial(store.delete_if_status, status="error")
    )
    with pytest.raises(DeleteIntentError) as raised:
        delete("saved1")

    assert raised.value.job_id == "saved1"
    assert raised.value.path == job_dir / ".delete-intent"
    assert str(raised.value) == (
        f"Could not write the delete-intent marker {job_dir / '.delete-intent'} "
        "for job 'saved1': [Errno 28] No space left on device"
    )
    assert store.get("saved1") is not None
    assert (job_dir / "audio.wav").read_bytes() == b"RIFF"
    assert sorted(p.name for p in (tmp_path / "jobs").iterdir()) == ["saved1"]
    assert not (tmp_path / "deleted-jobs" / "saved1").exists()

    # Nothing for a sweep to reclaim, and a retry once the marker can be
    # written completes the delete.
    monkeypatch.undo()
    store.sweep_orphan_job_dirs()
    assert (job_dir / "audio.wav").read_bytes() == b"RIFF"
    assert store.delete("saved1") is True
    assert store.get("saved1") is None
    assert not job_dir.exists()


def test_delete_without_a_job_directory_still_deletes_the_row(tmp_path: Path) -> None:
    """A missing directory leaves nothing on disk to strand, so the marker
    is not required and the row delete goes ahead."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="dirless1", input={}))
    shutil.rmtree(tmp_path / "jobs" / "dirless1")

    assert store.delete("dirless1") is True

    assert store.get("dirless1") is None
    assert (tmp_path / "deleted-jobs" / "dirless1").exists()
