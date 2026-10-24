"""Job store directory entries (creation, delete marker) are fsync'd."""

from __future__ import annotations

import errno
import os
import stat
from pathlib import Path

import pytest

from tests.helpers.fsync_trace import FsyncTrace
from vocal_analyzer.storage.delete_intent import DeleteIntentError, mark_delete_intent
from vocal_analyzer.storage.jobs import Job, JobStore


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
