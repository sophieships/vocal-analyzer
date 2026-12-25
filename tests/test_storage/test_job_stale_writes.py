"""Which write wins when an analysis is retried, restored or repeated."""

from __future__ import annotations

from pathlib import Path

from vocal_analyzer.cli.migrate_cmd import migrate_storage
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore


def _saved(
    store: JobStore, job_id: str, *, recorded: str, analyzed: str, record_id: str = "take"
) -> None:
    store.create(
        Job.new(id=job_id, label="Take", input={"record_id": record_id}).with_updates(
            status="done", phase="done", created_at=recorded, updated_at=analyzed
        )
    )


def test_a_worker_given_up_on_cannot_finish_the_retry_that_replaced_it(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    store.create(Job.new(id="take"))
    assert store.advance("take", expect=("queued", 0), to="analyzing")
    # The first worker is given up on (attempt 1) and the person retries (attempt 2).
    assert store.advance("take", expect=("analyzing", 0), to="error")
    assert store.advance("take", expect=("error", 1), to="queued", bump_attempt=True)
    assert store.advance("take", expect=("queued", 2), to="analyzing")

    late = store.advance("take", expect=("analyzing", 0), to="done", result={"from": "first"})

    assert late is None
    job = store.get("take")
    assert job is not None
    assert (job.status, job.attempt, job.result) == ("analyzing", 2, None)
    assert store.advance("take", expect=("analyzing", 2), to="done", result={"from": "retry"})
    finished = store.get("take")
    assert finished is not None
    assert finished.result == {"from": "retry"}


def test_a_recording_added_back_after_a_delete_survives_an_index_rebuild(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    _saved(store, "back", recorded="2026-01-01T00:00:00+00:00", analyzed="2026-01-01T00:01:00Z")
    # Undoing a restore deletes like this, and restoring again adds the same id.
    assert store.delete("back")
    _saved(store, "back", recorded="2026-01-01T00:00:00+00:00", analyzed="2026-01-01T00:01:00Z")
    (tmp_path / "history.json").write_text("[]")

    summary = migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert (summary.errors, summary.jobs_indexed) == ((), 1)
    assert JobStore(tmp_path).get("back") is not None


def test_a_practice_take_opens_its_latest_recording_even_if_an_older_one_changed_since(
    tmp_path: Path,
) -> None:
    store = JobStore(tmp_path)
    # Created newest first, and the ids sort the other way too, so only the dates can decide.
    _saved(store, "a", recorded="2026-01-02T00:00:00+00:00", analyzed="2026-01-02T00:00:00+00:00")
    _saved(store, "b", recorded="2026-01-01T00:00:00+00:00", analyzed="2026-01-03T00:00:00+00:00")

    assert store.analyses_by_record() == {"take": "a"}


def test_a_practice_take_opens_the_latest_analysis_of_one_recording(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    # A re-run keeps the recording's date, so the analysis date decides, not the id.
    recorded = "2026-01-01T00:00:00+00:00"
    _saved(store, "a", recorded=recorded, analyzed="2026-01-05T00:00:00+00:00")
    _saved(store, "b", recorded=recorded, analyzed="2026-01-01T00:00:00+00:00")
    _saved(store, "c", recorded=recorded, analyzed="2026-01-04T00:00:00+00:00", record_id="other")

    assert store.analyses_by_record() == {"take": "a", "other": "c"}
