"""Coverage for the Server-Sent Events job stream (``/jobs/{id}/events``).

The streamed ``_iter_events`` generator inside ``web.api.job_events`` was
the largest single untested branch in the web layer (issue #206). These
tests drive every exit of that generator through ``TestClient`` without
waiting on the real 15 s keepalive timeout: snapshot fast-paths (done /
error), the live-event loop (progress → done, live error), the
``queue.Empty`` keepalive branch, and the job-vanished-mid-stream guard.
The event bus is replaced per test so a pre-filled or fake subscriber
queue makes the stream deterministic. A second group pins the
producer→consumer contract end-to-end: the real ``_publish_job_update``
emits onto the real bus and the stream forwards exactly those frames.
"""

from __future__ import annotations

import json
import queue

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.storage.jobs import Job, JobStore
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.events import JobEvent, JobEventBus

EVENTS_URL = "/api/v1/jobs/{job_id}/events"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A TestClient with an isolated job store and a fresh event bus.

    ``_expire_jobs`` is neutralised so the stale-job watchdog can never
    flip a freshly-seeded ``analyzing`` job to ``error`` mid-test if the
    timeout is ever tuned down toward test timescales.
    """
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path / "jobstore"))
    monkeypatch.setattr(analysis_runtime, "_event_bus", JobEventBus())
    monkeypatch.setattr(analysis_runtime, "_expire_jobs", lambda *a, **k: None)
    with TestClient(create_app()) as test_client:
        yield test_client


def _seed(job_id: str, *, status: str, error: str | None = None) -> None:
    """Persist a job in a given status directly (no analysis run)."""
    job = Job.new(id=job_id, input={}, filename="voice.wav").with_updates(
        status=status,
        phase=status,
        message=status.capitalize(),
        error=({"code": "job_not_complete", "message": error} if error else None),
    )
    analysis_runtime._get_job_store().create(job)


def _parse_sse(body: str) -> list[tuple[str, dict | None]]:
    """Parse an SSE body into ``(event, data)`` pairs.

    Keepalive comment frames (``: keepalive``) are surfaced as
    ``("keepalive", None)`` so tests can assert they were emitted.
    """
    out: list[tuple[str, dict | None]] = []
    for block in body.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        if block.startswith(":"):
            out.append(("keepalive", None))
            continue
        event = data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event is not None:
            out.append((event, data))
    return out


def test_returns_404_when_job_missing(client):
    response = client.get(EVENTS_URL.format(job_id="nope"))
    assert response.status_code == 404
    assert response.json()["code"] == "job_not_found"


def test_snapshot_then_done_for_completed_job(client):
    _seed("done-job", status="done")

    response = client.get(EVENTS_URL.format(job_id="done-job"))

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    events = _parse_sse(response.text)
    assert [name for name, _ in events] == ["snapshot", "done"]
    assert events[0][1]["phase"] == "done"
    assert events[1][1] == {"job_id": "done-job"}


def test_snapshot_error_passes_through_message(client):
    _seed("err-job", status="error", error="boom")

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="err-job")).text)

    assert [name for name, _ in events] == ["snapshot", "error"]
    assert events[1][1] == {"code": "job_not_complete", "message": "boom"}


def test_live_progress_then_done(client, monkeypatch):
    _seed("run-job", status="analyzing")
    feed: queue.Queue = queue.Queue()
    feed.put(JobEvent("progress", {"phase": "analyzing", "fraction": 0.7}))
    feed.put(JobEvent("done", {"job_id": "run-job"}))
    monkeypatch.setattr(analysis_runtime._event_bus, "subscribe", lambda job_id: feed)

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="run-job")).text)

    assert [name for name, _ in events] == ["snapshot", "progress", "done"]
    assert events[1][1]["fraction"] == 0.7


def test_live_error_event_terminates_stream(client, monkeypatch):
    _seed("run-job", status="analyzing")
    feed: queue.Queue = queue.Queue()
    feed.put(JobEvent("error", {"code": "job_not_complete", "message": "late failure"}))
    monkeypatch.setattr(analysis_runtime._event_bus, "subscribe", lambda job_id: feed)

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="run-job")).text)

    assert [name for name, _ in events] == ["snapshot", "error"]
    assert events[1][1]["message"] == "late failure"


def test_keepalive_emitted_then_done(client, monkeypatch):
    """An empty subscriber emits a keepalive, then the next event ends it."""
    _seed("run-job", status="analyzing")

    class _FlakySubscriber:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, timeout: float | None = None) -> JobEvent:
            self.calls += 1
            if self.calls == 1:
                raise queue.Empty
            return JobEvent("done", {"job_id": "run-job"})

    monkeypatch.setattr(analysis_runtime._event_bus, "subscribe", lambda job_id: _FlakySubscriber())

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="run-job")).text)

    assert [name for name, _ in events] == ["snapshot", "keepalive", "done"]


# ── Producer → consumer contract ────────────────────────────────────
# The live tests above hand-roll JobEvents to isolate the consumer. These
# instead drive the real producer (`_publish_job_update`) onto the real
# bus and read the stream, so a drift between the event shape the producer
# emits and the shape the stream forwards is caught.


def _publish_through_real_bus(job_id: str, *statuses, error: str | None = None) -> queue.Queue:
    """Subscribe to the real bus, then publish each status via the real
    producer. Returns the subscriber so the stream can consume it."""
    subscriber = analysis_runtime._event_bus.subscribe(job_id)
    for status in statuses:
        job = Job.new(id=job_id, input={}, filename="voice.wav").with_updates(
            status=status,
            phase=status,
            error=({"code": "job_not_complete", "message": error} if error else None),
        )
        analysis_runtime._publish_job_update(job_id, job)
    return subscriber


def test_producer_to_consumer_forwards_done(client, monkeypatch):
    _seed("e2e", status="analyzing")
    subscriber = _publish_through_real_bus("e2e", "done")
    monkeypatch.setattr(analysis_runtime._event_bus, "subscribe", lambda job_id: subscriber)

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="e2e")).text)

    assert [name for name, _ in events] == ["snapshot", "done"]
    assert events[1][1] == {"job_id": "e2e"}


def test_producer_to_consumer_forwards_error_message(client, monkeypatch):
    _seed("e2e", status="analyzing")
    subscriber = _publish_through_real_bus("e2e", "error", error="kaboom")
    monkeypatch.setattr(analysis_runtime._event_bus, "subscribe", lambda job_id: subscriber)

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="e2e")).text)

    assert [name for name, _ in events] == ["snapshot", "error"]
    assert events[1][1] == {"code": "job_not_complete", "message": "kaboom"}


def test_producer_to_consumer_forwards_progress_then_done(client, monkeypatch):
    _seed("e2e", status="analyzing")
    subscriber = _publish_through_real_bus("e2e", "analyzing", "done")
    monkeypatch.setattr(analysis_runtime._event_bus, "subscribe", lambda job_id: subscriber)

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="e2e")).text)

    assert [name for name, _ in events] == ["snapshot", "progress", "done"]
    assert events[1][1]["phase"] == "analyzing"


class _SequencedStore:
    """Returns a scripted sequence of jobs on successive ``get`` calls.

    ``job_events`` reads the store three times for a running job: the 404
    guard, the snapshot, and the post-keepalive re-poll. The last entry
    repeats for any further reads.
    """

    def __init__(self, sequence: list[Job | None]) -> None:
        self._sequence = sequence
        self.calls = 0

    def get(self, job_id: str):
        value = self._sequence[min(self.calls, len(self._sequence) - 1)]
        self.calls += 1
        return value


class _EmptyOnceSubscriber:
    """Raises ``queue.Empty`` on the first ``get`` to force a re-poll."""

    def __init__(self) -> None:
        self.calls = 0

    def get(self, timeout: float | None = None) -> JobEvent:
        self.calls += 1
        raise queue.Empty


def _running(job_id: str) -> Job:
    return Job.new(id=job_id, input={}, filename="voice.wav").with_updates(
        status="analyzing",
        phase="analyzing",
    )


def _finished(job_id: str, status: str, error: str | None = None) -> Job:
    return Job.new(id=job_id, input={}, filename="voice.wav").with_updates(
        status=status,
        phase=status,
        error=({"code": "job_not_complete", "message": error} if error else None),
    )


@pytest.mark.parametrize(
    ("repoll", "expected"),
    [
        (lambda: _finished("j", "done"), [("snapshot", None), ("done", None)]),
        (lambda: _finished("j", "error", "stalled"), [("snapshot", None), ("error", "stalled")]),
        (lambda: None, [("snapshot", None), ("error", None)]),
    ],
)
def test_repoll_after_keepalive_detects_terminal_state(client, monkeypatch, repoll, expected):
    """After an empty subscriber, the re-poll branch reports done / error /
    deleted from the store rather than emitting another keepalive."""
    store = _SequencedStore([_running("j"), _running("j"), repoll()])
    monkeypatch.setattr(analysis_runtime, "_get_job_store", lambda: store)
    monkeypatch.setattr(
        analysis_runtime._event_bus, "subscribe", lambda job_id: _EmptyOnceSubscriber()
    )

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="j")).text)

    assert [name for name, _ in events] == [name for name, _ in expected]
    assert events[0][1]["phase"] == "analyzing"
    terminal_name, terminal_hint = expected[1]
    if terminal_name == "error" and terminal_hint:
        assert events[1][1]["message"] == terminal_hint
    elif terminal_name == "error":
        assert events[1][1]["code"] == "job_not_found"


def test_unexpected_error_in_stream_emits_error_frame(client, monkeypatch):
    """An unexpected exception inside the generator is caught and reported
    as a single error frame instead of tearing down the response."""
    _seed("run-job", status="analyzing")

    class _BoomSubscriber:
        def get(self, timeout: float | None = None) -> JobEvent:
            raise RuntimeError("subscriber exploded")

    monkeypatch.setattr(analysis_runtime._event_bus, "subscribe", lambda job_id: _BoomSubscriber())

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="run-job")).text)

    assert [name for name, _ in events] == ["snapshot", "error"]
    assert events[1][1]["message"] == "Job event stream failed."


def test_job_vanishes_after_snapshot_lookup(client, monkeypatch):
    """If the job disappears between the 404 check and the snapshot read,
    the stream emits a single error frame instead of crashing."""
    present = Job.new(id="ghost", input={}, filename="voice.wav").with_updates(
        status="analyzing",
        phase="analyzing",
    )

    class _VanishingStore:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, job_id: str):
            self.calls += 1
            return present if self.calls == 1 else None

    store = _VanishingStore()
    monkeypatch.setattr(analysis_runtime, "_get_job_store", lambda: store)

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="ghost")).text)

    assert [name for name, _ in events] == ["error"]
    assert events[0][1]["code"] == "job_not_found"
