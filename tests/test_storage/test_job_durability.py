"""Creating a job makes its directory entry durable before the blobs land."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.helpers.fsync_trace import FsyncTrace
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
