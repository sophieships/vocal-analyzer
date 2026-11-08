"""The stale-job watchdog: which rows it errors or deletes, and the guard on its flip."""

from __future__ import annotations

import queue
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.helpers.web_api import _corrupt_job_result, _seed_job
from vocal_analyzer.web import analysis_runtime, job_maintenance
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings

STALE_AT = 0.0
NOW = 10_000.0


def _seed_running(job_id: str, *, attempt: int) -> str:
    """Seed an ``analyzing`` job at ``attempt`` whose last progress write was at STALE_AT."""
    _seed_job(job_id, status="analyzing", last_heartbeat=STALE_AT)
    store = analysis_runtime._get_job_store()
    seeded = store.get(job_id)
    assert seeded is not None
    store.update(job_id, attempt=attempt, updated_at=seeded.updated_at)
    return seeded.updated_at


def test_watchdog_leaves_a_queued_job_a_worker_holds(client, monkeypatch):
    """A job waiting behind busy workers is not stalled: it has not started yet."""
    _seed_job("waiting", status="queued", last_heartbeat=STALE_AT)
    monkeypatch.setattr(analysis_runtime, "_submitted_attempts", {("waiting", 0)})

    job_maintenance.watchdog_check(now=NOW)

    job = analysis_runtime._get_job_store().get("waiting")
    assert job is not None
    assert job.status == "queued"
    assert job.attempt == 0


def test_watchdog_errors_a_queued_job_whose_attempt_no_worker_holds(client, monkeypatch):
    """Only the attempt handed to the executor counts; an older attempt's entry does not."""
    _seed_job("stranded", status="queued", last_heartbeat=STALE_AT)
    store = analysis_runtime._get_job_store()
    seeded = store.get("stranded")
    assert seeded is not None
    store.update("stranded", attempt=3, updated_at=seeded.updated_at)
    monkeypatch.setattr(analysis_runtime, "_submitted_attempts", {("stranded", 2)})

    job_maintenance.watchdog_check(now=NOW)

    job = store.get("stranded")
    assert job is not None
    assert job.status == "error"
    assert job.error is not None
    assert job.error["code"] == "job_not_complete"


def test_watchdog_leaves_a_job_that_wrote_progress_between_scan_and_flip(client, monkeypatch):
    """A heartbeat keeps the status and the attempt, so only ``updated_at`` shows it."""
    _seed_running("beating", attempt=1)
    store = analysis_runtime._get_job_store()
    original_list_active = store.list_active

    def list_then_heartbeat(**kwargs):
        rows = original_list_active(**kwargs)
        analysis_runtime._update_job(
            "beating", attempt=1, status="analyzing", progress="Analyzing pitch..."
        )
        return rows

    monkeypatch.setattr(store, "list_active", list_then_heartbeat)

    job_maintenance.watchdog_check(now=NOW)

    job = store.get("beating")
    assert job is not None
    assert job.status == "analyzing"
    assert job.attempt == 1


def test_watchdog_leaves_a_new_attempt_that_kept_the_scanned_timestamp(client, monkeypatch):
    """A retry that lands between scan and flip with the same ``updated_at`` keeps running."""
    scanned_updated_at = _seed_running("retried", attempt=1)
    store = analysis_runtime._get_job_store()
    original_list_active = store.list_active

    def list_then_retry(**kwargs):
        rows = original_list_active(**kwargs)
        store.update("retried", attempt=2, updated_at=scanned_updated_at)
        return rows

    monkeypatch.setattr(store, "list_active", list_then_retry)

    job_maintenance.watchdog_check(now=NOW)

    job = store.get("retried")
    assert job is not None
    assert job.status == "analyzing"
    assert job.attempt == 2


def test_a_submitted_job_waits_queued_until_its_worker_ends(client, monkeypatch):
    """Submit hands the attempt to the executor, so the watchdog leaves the waiting row
    alone; once the worker returns without moving it, the row is stranded and errored."""
    _seed_job("handed", status="held", last_heartbeat=STALE_AT)
    monkeypatch.setattr(analysis_runtime, "_submitted_attempts", set())
    handed: list[tuple] = []
    monkeypatch.setattr(analysis_runtime._executor, "submit", lambda *a, **k: handed.append((a, k)))
    store = analysis_runtime._get_job_store()
    plan = analysis_runtime._plan_analysis(AnalysisSettings())

    analysis_runtime._submit_analysis("handed", Path("voice.wav"), plan)
    # A far-future sweep: the submit time is long past the timeout.
    later = datetime(2100, 1, 1, tzinfo=UTC).timestamp()
    job_maintenance.watchdog_check(now=later)

    waiting = store.get("handed")
    assert waiting is not None
    assert (waiting.status, waiting.attempt) == ("queued", 1)

    # The worker ends without a progress write (its first write was refused).
    monkeypatch.setattr(analysis_runtime, "_update_job", lambda *a, **k: False)
    (func, *args), kwargs = handed[0]
    func(*args, **kwargs)
    job_maintenance.watchdog_check(now=later)

    stranded = store.get("handed")
    assert stranded is not None
    assert stranded.status == "error"


def test_watchdog_skips_corrupt_jobs_and_errors_a_stranded_queued_job(client):
    """A queued job that no worker holds (its submit raised after the move to queued)
    is errored once stale, and a corrupt blob elsewhere does not stop the sweep."""
    now = datetime(2026, 6, 2, 12, tzinfo=UTC).timestamp()
    _seed_job("broken", status="done", result={"analysis": {}}, last_heartbeat=now)
    _corrupt_job_result("broken")
    _seed_job(
        "stuck",
        status="queued",
        last_heartbeat=now - job_maintenance.WATCHDOG_TIMEOUT_SECONDS - 1,
    )

    job_maintenance.watchdog_check(now=now)

    stuck = analysis_runtime._get_job_store().get("stuck")
    assert stuck is not None
    assert stuck.status == "error"
    assert stuck.error is not None
    assert stuck.error["code"] == "job_not_complete"


def test_status_endpoint_surfaces_watchdog_error(client, monkeypatch):
    """A stuck job is surfaced through the real `/api/v1/jobs/{job_id}` path."""
    _seed_job("http_stuck", status="analyzing", last_heartbeat=100.0)
    job_maintenance.watchdog_check(now=100.0 + job_maintenance.WATCHDOG_TIMEOUT_SECONDS + 1)

    resp = client.get("/api/v1/jobs/http_stuck")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "error"
    assert body["error"]["message"] == job_maintenance.WATCHDOG_STUCK_ERROR_MESSAGE


@pytest.mark.parametrize(
    ("heartbeat_offset", "expected_status"),
    [
        (-1, "error"),  # strictly older than cutoff → stale
        (0, "error"),  # exactly at cutoff → stale (`<=` boundary)
        (+1, "analyzing"),  # strictly newer than cutoff → fresh
    ],
)
def test_watchdog_cutoff_is_inclusive(client, heartbeat_offset, expected_status):
    """Pin the boundary: ``last_heartbeat <= cutoff`` counts as stuck."""
    now = 10_000.0
    cutoff = now - job_maintenance.WATCHDOG_TIMEOUT_SECONDS
    _seed_job(
        "boundary",
        status="analyzing",
        last_heartbeat=cutoff + heartbeat_offset,
    )

    job_maintenance.watchdog_check(now=now)

    snapshot = analysis_runtime._get_job_snapshot("boundary")
    assert snapshot is not None
    assert snapshot["status"] == expected_status


def test_watchdog_handles_mixed_state_in_one_pass(client):
    """Mixed-state sweep: two stuck + one progressing + one terminal.

    Pins the sweep's state-machine behaviour: each job is classified
    independently, and a future "simplification" that short-circuits
    on first match (e.g. early return, break-on-flip) would fail here.
    Not a race test — true concurrent-flip races can't be exercised
    without hooking inside the critical section; the atomic design is
    reviewed by inspection of `watchdog_check`.
    """
    now = 10_000.0
    _seed_job("stuck_a", status="analyzing", last_heartbeat=0.0)
    _seed_job("stuck_b", status="transcribing", last_heartbeat=0.0)
    _seed_job("fresh", status="analyzing", last_heartbeat=now)
    _seed_job(
        "terminal",
        status="done",
        last_heartbeat=0.0,
        completed_at=0.0,
        result={"ok": True},
    )

    job_maintenance.watchdog_check(now=now)

    assert analysis_runtime._get_job_snapshot("stuck_a")["status"] == "error"
    assert analysis_runtime._get_job_snapshot("stuck_b")["status"] == "error"
    assert analysis_runtime._get_job_snapshot("fresh")["status"] == "analyzing"
    assert analysis_runtime._get_job_snapshot("terminal")["status"] == "done"


def test_watchdog_scan_does_not_read_result_blobs(client, monkeypatch):
    """H1: the sweep is an index-only scan — it never reads a done job's blob.

    Completed sessions dominate the store; opening each result.json per sweep is
    the O(N) hot path this fixes. Only the one stale job the sweep actually flips
    is read (the status-guarded transition re-reads it under the lock).
    """
    now = 10_000.0
    for i in range(3):
        _seed_job(f"done-{i}", status="done", last_heartbeat=0.0, result={"blob": i})
    _seed_job("stale", status="analyzing", last_heartbeat=0.0)

    store = analysis_runtime._get_job_store()
    read_ids: list[str] = []
    original_get = store.get
    monkeypatch.setattr(
        store, "get", lambda job_id: (read_ids.append(job_id), original_get(job_id))[1]
    )

    job_maintenance.watchdog_check(now=now)

    # No completed blob was opened; only the flipped job was read.
    assert not any(job_id.startswith("done-") for job_id in read_ids)
    assert analysis_runtime._get_job_snapshot("stale")["status"] == "error"


def test_watchdog_does_not_overwrite_job_completed_between_scan_and_flip(client, monkeypatch):
    """H2: a worker that lands ``done`` between scan and flip keeps its result,
    and the lost flip publishes no phantom ``error`` event over SSE/WS."""
    now = 10_000.0
    _seed_job("racer", status="analyzing", last_heartbeat=0.0)
    store = analysis_runtime._get_job_store()

    original_list_active = store.list_active

    def racing_list_active(**kwargs):
        rows = original_list_active(**kwargs)
        # The worker completes the job right after the sweep snapshots it stale.
        store.update("racer", status="done", result={"ok": True})
        return rows

    monkeypatch.setattr(store, "list_active", racing_list_active)

    subscriber = analysis_runtime._event_bus.subscribe("racer")
    try:
        job_maintenance.watchdog_check(now=now)
    finally:
        analysis_runtime._event_bus.unsubscribe("racer", subscriber)

    job = store.get("racer")
    assert job is not None
    assert job.status == "done"
    assert job.result == {"ok": True}

    # The losing flip must not emit an error event onto a job the client already
    # saw resolve to done: the watchdog transition returns None and stays silent.
    events = []
    while True:
        try:
            events.append(subscriber.get_nowait())
        except queue.Empty:
            break
    assert not any(event.type == "error" for event in events)


def test_expire_jobs_throttles_request_triggered_sweeps(client, monkeypatch):
    """H1: without an explicit ``now``, sweeps are floored to one per interval."""
    monkeypatch.setattr(job_maintenance, "WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS", 60.0)
    monkeypatch.setattr(job_maintenance, "_last_watchdog_sweep_monotonic", None)
    calls = 0

    def counting_check(now=None):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(job_maintenance, "watchdog_check", counting_check)

    job_maintenance.expire_jobs()
    job_maintenance.expire_jobs()
    job_maintenance.expire_jobs()

    assert calls == 1  # subsequent request-triggered sweeps are throttled out

    # An explicit now= (tests driving a fixed clock) always bypasses the throttle.
    job_maintenance.expire_jobs(now=123.0)
    job_maintenance.expire_jobs(now=124.0)
    assert calls == 3


def test_watchdog_deletes_stale_held_jobs_with_their_audio(client):
    """An abandoned hold (recap never resolved) is DELETED by the sweep —
    erroring it would strand a WAV no API path can remove."""
    _seed_job("held-stale", status="held", last_heartbeat=100.0)
    audio = Path(analysis_runtime._get_job_store().get("held-stale").audio_path)
    assert audio.exists()

    job_maintenance.watchdog_check(now=100.0 + job_maintenance.WATCHDOG_TIMEOUT_SECONDS + 1)

    assert analysis_runtime._get_job_store().get("held-stale") is None
    assert not audio.exists()


def test_watchdog_held_delete_db_error_does_not_abort_the_sweep(client, monkeypatch):
    """A transient DB error deleting one stale hold must be isolated: the sweep
    keeps going (and never bubbles a 500 out of the calling route)."""

    now = 100.0 + job_maintenance.WATCHDOG_TIMEOUT_SECONDS + 1
    _seed_job("held-boom", status="held", last_heartbeat=100.0)
    _seed_job("stuck-after", status="analyzing", last_heartbeat=100.0)
    store = analysis_runtime._get_job_store()

    def boom(job_id, status):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(store, "delete_if_status", boom)

    # Must not raise despite the held-delete failing.
    job_maintenance.watchdog_check(now=now)

    # The other stale job is still flipped — the sweep was not aborted.
    assert analysis_runtime._get_job_snapshot("stuck-after")["status"] == "error"


def test_watchdog_leaves_fresh_held_jobs_alone(client):
    """A hold inside the timeout window — a recap the user is looking at —
    must survive the sweep untouched."""
    _seed_job("held-fresh", status="held", last_heartbeat=100.0)

    job_maintenance.watchdog_check(now=100.0 + job_maintenance.WATCHDOG_TIMEOUT_SECONDS - 5)

    job = analysis_runtime._get_job_store().get("held-fresh")
    assert job is not None
    assert job.status == "held"


def test_reconcile_deletes_held_jobs_from_a_previous_process(client):
    """A restart kills the recap that owned the hold — nothing can resolve it
    now, so reconcile deletes it instead of stranding an errored WAV."""
    _seed_job("held-orphan", status="held")
    audio = Path(analysis_runtime._get_job_store().get("held-orphan").audio_path)

    job_maintenance.reconcile_abandoned_jobs()

    assert analysis_runtime._get_job_store().get("held-orphan") is None
    assert not audio.exists()
