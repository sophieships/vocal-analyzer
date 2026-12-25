"""Paging through saved sessions when some of them cannot be read."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from tests.helpers.jobs import finish
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore

Lister = Callable[[JobStore], Callable[..., tuple[list, str | None]]]
_LISTINGS = [
    pytest.param(lambda store: store.list, id="jobs"),
    pytest.param(lambda store: store.list_session_headlines, id="headlines"),
]


def _store(root: Path, sessions: str) -> JobStore:
    """A store with one session per letter, oldest first; ``x`` marks an unreadable one.

    No session has headline metrics, so the headline listing has to open each result file.
    """
    store = JobStore(root)
    for day, readable in enumerate(sessions, start=1):
        job_id = f"day-{day}"
        store.create(
            Job.new(id=job_id, input={}, label=job_id).with_updates(
                created_at=f"2026-01-{day:02d}T00:00:00+00:00"
            )
        )
        finish(store, job_id, result={"metrics": []})
        if readable == "x":
            (store.jobs_dir / job_id / "result.json").write_text("{not-json}")
    return store


def _pages(store: JobStore, listing: Lister, limit: int) -> list[list[str]]:
    """The ids on each page, following cursors to the end."""
    pages: list[list[str]] = []
    cursor: str | None = None
    # Every page reads at least one session, so there are never more pages than sessions.
    for _ in range(10):
        items, cursor = listing(store)(
            kind="analyze",
            status="done",
            label_set=True,
            limit=limit,
            cursor=cursor,
            skip_read_errors=True,
        )
        pages.append([item.id for item in items])
        if cursor is None:
            return pages
    pytest.fail(f"paging did not end: {pages}")


@pytest.mark.parametrize("listing", _LISTINGS)
@pytest.mark.parametrize("limit", [1, 2, 3])
def test_older_session_is_reached_past_unreadable_newer_ones(
    tmp_path: Path, listing: Lister, limit: int
) -> None:
    store = _store(tmp_path, "oxx")

    pages = _pages(store, listing, limit)

    assert [job_id for page in pages for job_id in page] == ["day-1"]


@pytest.mark.parametrize("listing", _LISTINGS)
def test_pages_with_some_unreadable_sessions_neither_repeat_nor_skip(
    tmp_path: Path, listing: Lister
) -> None:
    # Newest first, two sessions read per page: 7x 6 | 5 4x | 3x 2x | 1.
    store = _store(tmp_path, "oxxxoox")

    assert _pages(store, listing, 2) == [["day-6"], ["day-5"], [], ["day-1"]]
