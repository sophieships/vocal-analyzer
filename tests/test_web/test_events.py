from __future__ import annotations

import asyncio
import logging

from vocal_analyzer.web.events import SUBSCRIBER_QUEUE_MAXSIZE, JobEvent, JobEventBus


async def publish_and_deliver(bus: JobEventBus, event: JobEvent) -> None:
    """Publish from a worker thread, then let the loop run the delivery it queued.

    Awaiting a worker that has already finished can return without a loop iteration.
    """
    await asyncio.to_thread(bus.publish, "job-1", event)
    await asyncio.sleep(0)


def test_event_bus_drops_full_subscriber() -> None:
    async def run() -> None:
        bus = JobEventBus()
        subscriber = bus.subscribe("job-1")

        for idx in range(SUBSCRIBER_QUEUE_MAXSIZE):
            subscriber.put_nowait(JobEvent("progress", {"idx": idx}))

        await publish_and_deliver(bus, JobEvent("done", {"job_id": "job-1"}))

        assert subscriber.full()
        replacement = bus.subscribe("job-1")
        await publish_and_deliver(bus, JobEvent("done", {"job_id": "job-1"}))
        assert replacement.get_nowait().type == "done"

    asyncio.run(run())


def test_unsubscribed_queue_gets_no_later_events() -> None:
    async def run() -> None:
        bus = JobEventBus()
        leaving = bus.subscribe("job-1")
        staying = bus.subscribe("job-1")

        bus.unsubscribe("job-1", leaving)
        await publish_and_deliver(bus, JobEvent("progress", {"idx": 1}))

        assert leaving.empty()
        assert staying.get_nowait().data == {"idx": 1}

    asyncio.run(run())


def test_full_subscriber_is_dropped_once_and_gets_no_later_events(caplog) -> None:
    async def run() -> None:
        bus = JobEventBus()
        subscriber = bus.subscribe("job-1")
        for idx in range(SUBSCRIBER_QUEUE_MAXSIZE):
            subscriber.put_nowait(JobEvent("progress", {"idx": idx}))

        with caplog.at_level(logging.WARNING, logger="vocal_analyzer.web.events"):
            await publish_and_deliver(bus, JobEvent("progress", {"idx": "overflow"}))
            while not subscriber.empty():
                subscriber.get_nowait()
            await publish_and_deliver(bus, JobEvent("done", {"job_id": "job-1"}))

        assert subscriber.empty()
        assert [r.getMessage() for r in caplog.records] == [
            "Dropping stale SSE subscriber for job job-1."
        ]

    asyncio.run(run())
