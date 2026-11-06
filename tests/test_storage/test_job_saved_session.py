"""JobStore.has_saved_session: whether any analysis finished and was saved."""

from __future__ import annotations

from pathlib import Path

from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore


def test_has_saved_session_counts_only_finished_analyses(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    assert store.has_saved_session() is False

    store.create(Job.new(input={}, filename="queued.wav"))
    store.create(Job.new(input={}, filename="failed.wav").with_updates(status="error"))
    assert store.has_saved_session() is False

    store.create(Job.new(input={}, filename="done.wav").with_updates(status="done"))
    assert store.has_saved_session() is True
