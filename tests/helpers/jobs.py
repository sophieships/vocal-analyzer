"""Seed jobs in any status the way the code reaches it."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from vocal_analyzer.storage.job_rows import INITIAL, Job
from vocal_analyzer.storage.jobs import JobStore


def create_in_status(store: JobStore, job: Job) -> Job:
    """Create ``job``; a transcribing or analyzing job is created queued and advanced, keeping
    its ``message`` and ``updated_at``."""
    if job.status in INITIAL:
        return store.create(job)
    store.create(replace(job, status="queued", phase="queued"))
    moved = store.advance(
        job.id,
        expect=("queued", job.attempt),
        to=job.status,
        message=job.message,
        updated_at=job.updated_at,
    )
    assert moved is not None
    return moved


def finish(store: JobStore, job_id: str, **fields: Any) -> Job | None:
    """Move a queued job at attempt 0 through analyzing to done, as its worker would."""
    store.advance(job_id, expect=("queued", 0), to="analyzing")
    return store.advance(job_id, expect=("analyzing", 0), to="done", **fields)
