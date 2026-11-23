from __future__ import annotations

import logging

from vocal_analyzer.web.events import SUBSCRIBER_QUEUE_MAXSIZE, JobEvent, JobEventBus


def test_event_bus_drops_full_subscriber() -> None:
    bus = JobEventBus()
    subscriber = bus.subscribe("job-1")

    for idx in range(SUBSCRIBER_QUEUE_MAXSIZE):
        subscriber.put_nowait(JobEvent("progress", {"idx": idx}))

    bus.publish("job-1", JobEvent("done", {"job_id": "job-1"}))

    assert subscriber.full()
    replacement = bus.subscribe("job-1")
    bus.publish("job-1", JobEvent("done", {"job_id": "job-1"}))
    assert replacement.get_nowait().type == "done"


def test_unsubscribed_queue_gets_no_later_events() -> None:
    bus = JobEventBus()
    leaving = bus.subscribe("job-1")
    staying = bus.subscribe("job-1")

    bus.unsubscribe("job-1", leaving)
    bus.publish("job-1", JobEvent("progress", {"idx": 1}))

    assert leaving.empty()
    assert staying.get_nowait().data == {"idx": 1}


def test_full_subscriber_is_dropped_once_and_gets_no_later_events(caplog) -> None:
    bus = JobEventBus()
    subscriber = bus.subscribe("job-1")
    for idx in range(SUBSCRIBER_QUEUE_MAXSIZE):
        subscriber.put_nowait(JobEvent("progress", {"idx": idx}))

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.web.events"):
        bus.publish("job-1", JobEvent("progress", {"idx": "overflow"}))
        while not subscriber.empty():
            subscriber.get_nowait()
        bus.publish("job-1", JobEvent("done", {"job_id": "job-1"}))

    assert subscriber.empty()
    assert [r.getMessage() for r in caplog.records] == [
        "Dropping stale SSE subscriber for job job-1."
    ]
