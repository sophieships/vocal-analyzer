"""Every job status change goes through ``JobStore.advance`` along an edge in ``EDGES`` (#1399)."""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from vocal_analyzer.storage.job_rows import EDGES, INITIAL, Job
from vocal_analyzer.storage.jobs import JobStore

STATUSES = ("queued", "held", "transcribing", "analyzing", "done", "error")
IDS = ("a", "b", "c")


def _row(store: JobStore, job_id: str) -> tuple[Any, ...] | None:
    row = store._connect().execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return None if row is None else tuple(row)


def _snapshot(store: JobStore, job_id: str) -> tuple[Any, ...]:
    blob = store.jobs_dir / job_id / "job.json"
    return _row(store, job_id), blob.read_bytes() if blob.exists() else None


class JobStoreTransitions(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.root = Path(tempfile.mkdtemp())
        self.store = JobStore(self.root)
        # The (status, attempt) last seen on each live row.
        self.seen: dict[str, tuple[str, int]] = {}

    def teardown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    @rule(job_id=st.sampled_from(IDS), status=st.sampled_from(STATUSES))
    def create(self, job_id: str, status: str) -> None:
        job = Job.new(id=job_id).with_updates(status=status, phase=status)
        before = _snapshot(self.store, job_id)
        if status not in INITIAL:
            with pytest.raises(ValueError, match=f"cannot be created {status}"):
                self.store.create(job)
            assert _snapshot(self.store, job_id) == before
            return
        if job_id in self.seen:
            with pytest.raises(sqlite3.IntegrityError):
                self.store.create(job)
            return
        self.store.create(job)
        self.seen[job_id] = (status, 0)

    @rule(
        job_id=st.sampled_from(IDS),
        to=st.sampled_from(STATUSES),
        stale=st.sampled_from(("none", "status", "attempt")),
        claimed=st.sampled_from(STATUSES),
        bump=st.booleans(),
    )
    def advance(self, job_id: str, to: str, stale: str, claimed: str, bump: bool) -> None:
        current = self.seen.get(job_id)
        status, attempt = current if current is not None else (claimed, 0)
        if stale == "status" and claimed != status:
            status = claimed
        elif stale == "attempt":
            attempt += 1
        else:
            stale = "none" if current is not None else "missing"
        before = _snapshot(self.store, job_id)
        if (status, to) not in EDGES:
            with pytest.raises(ValueError, match=f"{status} -> {to}"):
                self.store.advance(job_id, expect=(status, attempt), to=to, bump_attempt=bump)
            assert _snapshot(self.store, job_id) == before
            return
        moved = self.store.advance(job_id, expect=(status, attempt), to=to, bump_attempt=bump)
        if stale != "none":
            assert moved is None
            assert _snapshot(self.store, job_id) == before
            return
        assert moved is not None
        assert moved.status == to
        assert moved.attempt == attempt + (1 if bump or to == "error" else 0)

    @rule(job_id=st.sampled_from(IDS), status=st.sampled_from(STATUSES))
    def delete_if_status(self, job_id: str, status: str) -> None:
        if self.store.delete_if_status(job_id, status):
            del self.seen[job_id]

    @invariant()
    def every_change_follows_an_edge_and_no_attempt_goes_back(self) -> None:
        for job_id in IDS:
            row = (
                self.store._connect()
                .execute("SELECT status, attempt FROM jobs WHERE id = ?", (job_id,))
                .fetchone()
            )
            if row is None:
                assert job_id not in self.seen
                continue
            status, attempt = self.seen[job_id]
            if row["status"] != status:
                assert (status, row["status"]) in EDGES
            assert row["attempt"] >= attempt
            self.seen[job_id] = (row["status"], row["attempt"])


JobStoreTransitions.TestCase.settings = settings(
    max_examples=60,
    stateful_step_count=25,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
test_job_store_transitions = JobStoreTransitions.TestCase


def _running(tmp_path: Path) -> tuple[JobStore, Job]:
    store = JobStore(tmp_path)
    store.create(Job.new(id="run"))
    job = store.advance("run", expect=("queued", 0), to="analyzing", message="Analyzing...")
    assert job is not None
    return store, job


def test_a_flip_guarded_on_the_scanned_timestamp_loses_to_a_heartbeat(tmp_path):
    """Hazard 9: a heartbeat keeps the status and the attempt, so only ``updated_at`` shows it."""
    store, scanned = _running(tmp_path)
    beat = store.advance("run", expect=("analyzing", 0), to="analyzing", message="Pitch...")
    assert beat is not None
    assert beat.updated_at != scanned.updated_at

    flipped = store.advance(
        "run", expect=("analyzing", 0), expect_updated_at=scanned.updated_at, to="error"
    )

    assert flipped is None
    job = store.get("run")
    assert job is not None
    assert (job.status, job.attempt, job.message) == ("analyzing", 0, "Pitch...")


def test_analysis_never_steps_back_to_transcription(tmp_path):
    """Hazard 13: there is no analyzing → transcribing edge."""
    store, _ = _running(tmp_path)

    with pytest.raises(ValueError, match="analyzing -> transcribing"):
        store.advance("run", expect=("analyzing", 0), to="transcribing")

    job = store.get("run")
    assert job is not None
    assert job.status == "analyzing"


@pytest.mark.parametrize("field", ["status", "phase", "attempt"])
def test_a_field_update_cannot_change_the_status_phase_or_attempt(tmp_path, field):
    store, _ = _running(tmp_path)
    value: Any = 5 if field == "attempt" else "error"

    with pytest.raises(TypeError, match=field):
        store.update("run", **{field: value})

    job = store.get("run")
    assert job is not None
    assert (job.status, job.phase, job.attempt) == ("analyzing", "analyzing", 0)


def test_an_error_write_bumps_the_attempt_and_a_done_write_names_the_session(tmp_path):
    store = JobStore(tmp_path)
    store.create(Job.new(id="one", filename="take.wav"))
    store.create(Job.new(id="two"))
    store.advance("one", expect=("queued", 0), to="analyzing")
    store.advance("two", expect=("queued", 0), to="analyzing")

    done = store.advance("one", expect=("analyzing", 0), to="done", result={"ok": True})
    failed = store.advance("two", expect=("analyzing", 0), to="error")

    assert done is not None and (done.status, done.phase, done.attempt) == ("done", "done", 0)
    assert done.label == "take.wav"
    assert failed is not None and (failed.status, failed.attempt) == ("error", 1)


def test_reindex_restores_a_running_job_row_from_its_blob(tmp_path):
    """``migrate --rebuild-index`` re-creates the row of a job whatever its status."""
    _, running = _running(tmp_path / "old")
    shutil.copytree(tmp_path / "old" / "jobs", tmp_path / "new" / "jobs")
    rebuilt = JobStore(tmp_path / "new")
    blob = rebuilt.read_job_blob("run")
    assert blob is not None

    rebuilt.reindex(blob)

    job = rebuilt.get("run")
    assert job is not None
    assert (job.status, job.updated_at) == ("analyzing", running.updated_at)
