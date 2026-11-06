"""Job store directory entries (creation, delete marker, trash renames) are fsync'd."""

from __future__ import annotations

import errno
import os
import stat
import uuid
from base64 import urlsafe_b64encode
from pathlib import Path

import pytest

from tests.helpers.fsync_trace import FsyncTrace
from vocal_analyzer.storage.delete_intent import DeleteIntentError, mark_delete_intent
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore


def _fix_trash_nonce(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the next trash name ``<id>.deleting-abcdef12``."""
    monkeypatch.setattr(uuid, "uuid4", lambda: uuid.UUID("abcdef12" + "0" * 24))


def test_creating_a_job_fsyncs_jobs_dir_then_the_job_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = JobStore(tmp_path)
    trace = FsyncTrace(monkeypatch)

    store.create(Job.new(id="job-1", input={}, label="voice.wav"))

    assert trace.fsynced() == [
        tmp_path / "jobs",
        tmp_path / "jobs" / "job-1" / "job.json.tmp",
        tmp_path / "jobs" / "job-1",
    ]


def test_marking_delete_intent_fsyncs_the_job_dir_after_the_touch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="job-1", input={}))
    trace = FsyncTrace(monkeypatch)

    mark_delete_intent(tmp_path / "jobs" / "job-1")

    assert trace.events == [
        ("touch", tmp_path / "jobs" / "job-1" / ".delete-intent"),
        ("fsync", tmp_path / "jobs" / "job-1"),
    ]


def test_delete_aborts_when_the_marker_cannot_be_made_durable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A marker that may not survive an OS crash is the same risk as a missing
    one, so the delete stops before its row commit."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="job-1", input={}))
    real_fsync = os.fsync

    def failing_directory_fsync(fd: int) -> None:
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError(errno.EIO, "Input/output error")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", failing_directory_fsync)

    with pytest.raises(DeleteIntentError) as raised:
        store.delete("job-1")

    assert raised.value.path == tmp_path / "jobs" / "job-1" / ".delete-intent"
    monkeypatch.undo()
    assert store.get("job-1") is not None
    assert (tmp_path / "jobs" / "job-1" / "job.json").exists()


def test_delete_fsyncs_jobs_dir_after_moving_the_job_to_trash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="job-1", input={}))
    _fix_trash_nonce(monkeypatch)
    trace = FsyncTrace(monkeypatch)

    assert store.delete("job-1") is True

    assert trace.events[-2:] == [
        ("rename", tmp_path / "jobs" / "job-1.deleting-abcdef12"),
        ("fsync", tmp_path / "jobs"),
    ]
    assert not (tmp_path / "jobs" / "job-1.deleting-abcdef12").exists()


def test_cleanup_of_a_recreated_job_fsyncs_jobs_dir_after_handing_it_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The row exists again when the cleanup re-checks, so the directory is
    renamed back from trash and that rename is made durable."""
    store = JobStore(tmp_path)
    store.create(Job.new(id="job-1", input={}))
    _fix_trash_nonce(monkeypatch)
    trace = FsyncTrace(monkeypatch)

    store._remove_job_dir(tmp_path / "jobs" / "job-1")

    assert trace.events == [
        ("rename", tmp_path / "jobs" / "job-1.deleting-abcdef12"),
        ("rename", tmp_path / "jobs" / "job-1"),
        ("fsync", tmp_path / "jobs"),
    ]
    assert (tmp_path / "jobs" / "job-1" / "job.json").exists()


def test_sweep_fsyncs_both_parents_after_restoring_a_legacy_tombstone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="job-1", input={}))
    queue = tmp_path / "jobs" / ".delete-tombstones"
    queue.mkdir()
    encoded = urlsafe_b64encode(b"job-1").decode("ascii").rstrip("=")
    (tmp_path / "jobs" / "job-1").rename(queue / f"v1-{'0' * 32}-{encoded}")
    trace = FsyncTrace(monkeypatch)

    store.sweep_orphan_job_dirs()

    assert trace.events == [
        ("rename", tmp_path / "jobs" / "job-1"),
        ("fsync", tmp_path / "jobs"),
        ("fsync", tmp_path / "jobs" / ".delete-tombstones"),
    ]
    assert (tmp_path / "jobs" / "job-1" / "job.json").exists()
    assert not queue.exists()
