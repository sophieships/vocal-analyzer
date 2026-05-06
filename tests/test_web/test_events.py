from __future__ import annotations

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
