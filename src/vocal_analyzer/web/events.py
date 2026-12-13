"""In-process job event fanout for the local dashboard."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import AsyncGenerator
from contextlib import aclosing, suppress
from dataclasses import dataclass
from typing import Any, Literal

from anyio import create_task_group
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

JobEventType = Literal["snapshot", "progress", "done", "error"]
SUBSCRIBER_QUEUE_MAXSIZE = 256
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobEvent:
    type: JobEventType
    data: dict[str, Any]


class JobEventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[str, dict[asyncio.Queue[JobEvent], asyncio.AbstractEventLoop]] = {}

    def subscribe(self, job_id: str) -> asyncio.Queue[JobEvent]:
        subscriber: asyncio.Queue[JobEvent] = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_MAXSIZE)
        loop = asyncio.get_running_loop()
        with self._lock:
            self._subscribers.setdefault(job_id, {})[subscriber] = loop
        return subscriber

    def unsubscribe(self, job_id: str, subscriber: asyncio.Queue[JobEvent]) -> None:
        with self._lock:
            subscribers = self._subscribers.get(job_id)
            if not subscribers:
                return
            subscribers.pop(subscriber, None)
            if not subscribers:
                self._subscribers.pop(job_id, None)

    def publish(self, job_id: str, event: JobEvent) -> None:
        with self._lock:
            subscribers = list(self._subscribers.get(job_id, {}).items())
        for subscriber, loop in subscribers:
            try:
                loop.call_soon_threadsafe(self._deliver, job_id, subscriber, event)
            except RuntimeError:  # The subscriber's loop closed before delivery.
                self.unsubscribe(job_id, subscriber)

    def _deliver(self, job_id: str, subscriber: asyncio.Queue[JobEvent], event: JobEvent) -> None:
        with self._lock:
            if subscriber not in self._subscribers.get(job_id, {}):
                return
        try:
            subscriber.put_nowait(event)
        except asyncio.QueueFull:
            logger.warning("Dropping stale SSE subscriber for job %s.", job_id)
            self.unsubscribe(job_id, subscriber)


class JobEventStream(StreamingResponse):
    def __init__(self, events: AsyncGenerator[str, None]) -> None:
        super().__init__(events, media_type="text/event-stream")
        self._events = events

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async with create_task_group() as tasks:

            async def stream() -> None:
                try:
                    # A failed send can leave the iterator suspended at a yield.
                    async with aclosing(self._events):
                        with suppress(OSError):  # ASGI send reports a disconnected client.
                            await self.stream_response(send)
                finally:
                    tasks.cancel_scope.cancel()

            # Listen even with ASGI 2.4+, when idle streams may have no send to fail.
            tasks.start_soon(stream)
            await self.listen_for_disconnect(receive)
            tasks.cancel_scope.cancel()
