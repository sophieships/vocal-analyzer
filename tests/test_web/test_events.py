from __future__ import annotations

import asyncio
import logging

from vocal_analyzer.web.events import SUBSCRIBER_QUEUE_MAXSIZE, JobEvent, JobEventBus


async def next_event(subscriber: asyncio.Queue[JobEvent]) -> JobEvent:
    """Wait for delivery: `publish` returns before the event loop has run its callback."""
    return await asyncio.wait_for(subscriber.get(), timeout=5)


def test_event_bus_drops_full_subscriber() -> None:
    async def run() -> None:
        bus = JobEventBus()
        subscriber = bus.subscribe("job-1")

        for idx in range(SUBSCRIBER_QUEUE_MAXSIZE):
            subscriber.put_nowait(JobEvent("progress", {"idx": idx}))

        await asyncio.to_thread(bus.publish, "job-1", JobEvent("done", {"job_id": "job-1"}))

        assert subscriber.full()
        replacement = bus.subscribe("job-1")
        await asyncio.to_thread(bus.publish, "job-1", JobEvent("done", {"job_id": "job-1"}))
        assert (await next_event(replacement)).type == "done"

    asyncio.run(run())


def test_unsubscribed_queue_gets_no_later_events() -> None:
    async def run() -> None:
        bus = JobEventBus()
        leaving = bus.subscribe("job-1")
        staying = bus.subscribe("job-1")

        bus.unsubscribe("job-1", leaving)
        await asyncio.to_thread(bus.publish, "job-1", JobEvent("progress", {"idx": 1}))

        assert (await next_event(staying)).data == {"idx": 1}
        assert leaving.empty()

    asyncio.run(run())


def test_full_subscriber_is_dropped_once_and_gets_no_later_events(caplog) -> None:
    async def run() -> None:
        bus = JobEventBus()
        subscriber = bus.subscribe("job-1")
        for idx in range(SUBSCRIBER_QUEUE_MAXSIZE):
            subscriber.put_nowait(JobEvent("progress", {"idx": idx}))
        # Delivery follows subscription order, so the witness hears each event last.
        witness = bus.subscribe("job-1")

        with caplog.at_level(logging.WARNING, logger="vocal_analyzer.web.events"):
            await asyncio.to_thread(bus.publish, "job-1", JobEvent("progress", {"idx": "overflow"}))
            await next_event(witness)
            while not subscriber.empty():
                subscriber.get_nowait()
            await asyncio.to_thread(bus.publish, "job-1", JobEvent("done", {"job_id": "job-1"}))
            await next_event(witness)

        assert subscriber.empty()
        assert [r.getMessage() for r in caplog.records] == [
            "Dropping stale SSE subscriber for job job-1."
        ]

    asyncio.run(run())
