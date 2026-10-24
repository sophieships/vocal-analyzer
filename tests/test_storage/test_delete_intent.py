"""Delete-intent marker behaviour: what a delete leaves for the orphan sweep."""

from __future__ import annotations

from pathlib import Path

from vocal_analyzer.storage.jobs import Job, JobStore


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
