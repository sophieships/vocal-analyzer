"""Job event stream snapshots, keepalives, and connection lifecycle."""

from __future__ import annotations

import asyncio
import json

import pytest
from anyio.to_thread import current_default_thread_limiter
from httpx import ASGITransport, AsyncClient

from tests.helpers.jobs import create_in_status
from tests.helpers.web_api import _seed_job
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web import analysis_runtime, job_maintenance
from vocal_analyzer.web.events import JobEvent

EVENTS_URL = "/api/v1/jobs/{job_id}/events"


@pytest.fixture(autouse=True)
def disable_watchdog(monkeypatch):
    """Keep the request watchdog from changing a seeded job while it streams."""
    monkeypatch.setattr(job_maintenance, "expire_jobs", lambda *a, **k: None)


def _seed(job_id: str, *, status: str, error: str | None = None) -> None:
    """Persist a job in a given status directly (no analysis run)."""
    job = Job.new(id=job_id, input={}, filename="voice.wav").with_updates(
        status=status,
        phase=status,
        message=status.capitalize(),
        error=({"code": "job_not_complete", "message": error} if error else None),
    )
    create_in_status(analysis_runtime._get_job_store(), job)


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


def test_keepalive_emitted_then_done(client, monkeypatch):
    """An empty subscriber emits a keepalive, then the next event ends it."""
    _seed("run-job", status="analyzing")

    class _FlakySubscriber:
        def __init__(self) -> None:
            self.calls = 0

        async def get(self) -> JobEvent:
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError
            return JobEvent("done", {"job_id": "run-job"})

    monkeypatch.setattr(
        analysis_runtime.job_event_bus(), "subscribe", lambda job_id: _FlakySubscriber()
    )

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="run-job")).text)

    assert [name for name, _ in events] == ["snapshot", "keepalive", "done"]


# ── Producer → consumer contract ────────────────────────────────────
# Drive `_publish_job_update` onto the real bus and read the HTTP stream.


def _publish_through_real_bus(monkeypatch, *statuses, error: str | None = None) -> None:
    bus = analysis_runtime.job_event_bus()
    subscribe = bus.subscribe

    def subscribe_and_publish(job_id):
        subscriber = subscribe(job_id)
        for status in statuses:
            analysis_runtime._publish_job_update(job_id, _finished(job_id, status, error))
        return subscriber

    monkeypatch.setattr(bus, "subscribe", subscribe_and_publish)


def test_producer_to_consumer_forwards_done(client, monkeypatch):
    _seed("e2e", status="analyzing")
    _publish_through_real_bus(monkeypatch, "done")

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="e2e")).text)

    assert [name for name, _ in events] == ["snapshot", "done"]
    assert events[1][1] == {"job_id": "e2e"}


def test_producer_to_consumer_forwards_error_message(client, monkeypatch):
    _seed("e2e", status="analyzing")
    _publish_through_real_bus(monkeypatch, "error", error="kaboom")

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="e2e")).text)

    assert [name for name, _ in events] == ["snapshot", "error"]
    assert events[1][1] == {"code": "job_not_complete", "message": "kaboom"}


def test_producer_to_consumer_forwards_progress_then_done(client, monkeypatch):
    _seed("e2e", status="analyzing")
    _publish_through_real_bus(monkeypatch, "analyzing", "done")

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
    """Raises ``TimeoutError`` on the first ``get`` to force a re-poll."""

    def __init__(self) -> None:
        self.calls = 0

    async def get(self) -> JobEvent:
        self.calls += 1
        raise TimeoutError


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
def test_repoll_after_keepalive_detects_terminal_state(
    client, analysis_store, monkeypatch, repoll, expected
):
    """After an empty subscriber, the re-poll branch reports done / error /
    deleted from the store rather than emitting another keepalive."""
    store = _SequencedStore([_running("j"), _running("j"), repoll()])
    monkeypatch.setattr(analysis_store, "get", store.get)
    monkeypatch.setattr(
        analysis_runtime.job_event_bus(), "subscribe", lambda job_id: _EmptyOnceSubscriber()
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
        async def get(self) -> JobEvent:
            raise RuntimeError("subscriber exploded")

    monkeypatch.setattr(
        analysis_runtime.job_event_bus(), "subscribe", lambda job_id: _BoomSubscriber()
    )

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="run-job")).text)

    assert [name for name, _ in events] == ["snapshot", "error"]
    assert events[1][1]["message"] == "Job event stream failed."


def test_job_vanishes_after_snapshot_lookup(client, analysis_store, monkeypatch):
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
    monkeypatch.setattr(analysis_store, "get", store.get)

    events = _parse_sse(client.get(EVENTS_URL.format(job_id="ghost")).text)

    assert [name for name, _ in events] == ["error"]
    assert events[0][1]["code"] == "job_not_found"


async def _idle_stream(app, snapshot, disconnect, *, fail_send=False):
    path = EVENTS_URL.format(job_id="idle")
    requested = False

    async def receive():
        nonlocal requested
        if not requested:
            requested = True
            return {"type": "http.request", "body": b""}
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message.get("body", b"").startswith(b"event: snapshot\n"):
            snapshot.set()
            if fail_send:
                raise OSError("peer closed")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "method": "GET",
        "scheme": "http",
        "path": path,
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
    }
    await app(scope, receive, send)


def test_idle_event_streams_leave_workers_available_for_audio(client):
    _seed_job("idle", status="analyzing")

    async def exercise():
        disconnect = asyncio.Event()
        snapshots = [
            asyncio.Event() for _ in range(current_default_thread_limiter().total_tokens + 2)
        ]
        streams = [
            asyncio.create_task(_idle_stream(client.app, snapshot, disconnect))
            for snapshot in snapshots
        ]
        try:
            await asyncio.wait_for(
                asyncio.gather(*(event.wait() for event in snapshots)), timeout=2
            )
            async with AsyncClient(
                transport=ASGITransport(app=client.app), base_url=client.base_url
            ) as http:
                audio = await asyncio.wait_for(http.get("/api/v1/jobs/idle/audio"), timeout=0.75)
            assert audio.status_code == 200
            assert audio.content == b"RIFF"
        finally:
            disconnect.set()
            await asyncio.wait_for(asyncio.gather(*streams), timeout=0.75)

    asyncio.run(exercise())


@pytest.mark.parametrize("fail_send", [False, True])
def test_events_unsubscribe_promptly_when_transport_closes(client, monkeypatch, fail_send):
    _seed_job("idle", status="analyzing")
    bus = analysis_runtime.job_event_bus()
    unsubscribe = bus.unsubscribe
    removed = []

    def track_unsubscribe(job_id, subscriber):
        unsubscribe(job_id, subscriber)
        removed.append(job_id)

    monkeypatch.setattr(bus, "unsubscribe", track_unsubscribe)

    async def exercise():
        snapshot, disconnect = asyncio.Event(), asyncio.Event()
        stream = asyncio.create_task(
            _idle_stream(client.app, snapshot, disconnect, fail_send=fail_send)
        )
        await asyncio.wait_for(snapshot.wait(), timeout=1)
        if not fail_send:
            disconnect.set()
        try:
            await asyncio.wait_for(stream, timeout=0.75)
        except OSError:
            assert fail_send
        assert removed == ["idle"]

    asyncio.run(exercise())
