"""In-process job event fanout for the local dashboard."""

from __future__ import annotations

import logging
import queue
import threading
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Literal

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
        self._subscribers: dict[str, list[queue.Queue[JobEvent]]] = {}

    def subscribe(self, job_id: str) -> queue.Queue[JobEvent]:
        subscriber: queue.Queue[JobEvent] = queue.Queue(maxsize=SUBSCRIBER_QUEUE_MAXSIZE)
        with self._lock:
            self._subscribers.setdefault(job_id, []).append(subscriber)
        return subscriber

    def unsubscribe(self, job_id: str, subscriber: queue.Queue[JobEvent]) -> None:
        with self._lock:
            subscribers = self._subscribers.get(job_id)
            if not subscribers:
                return
            with suppress(ValueError):
                subscribers.remove(subscriber)
            if not subscribers:
                self._subscribers.pop(job_id, None)

    def publish(self, job_id: str, event: JobEvent) -> None:
        with self._lock:
            subscribers = list(self._subscribers.get(job_id, ()))
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(event)
            except queue.Full:
                logger.warning("Dropping stale SSE subscriber for job %s.", job_id)
                self.unsubscribe(job_id, subscriber)
