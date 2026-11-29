"""Analysis executor sizing and per-app worker lifetime."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterator
from concurrent.futures import Executor, Future, wait
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from pathlib import Path
from threading import Lock
from typing import Final, ParamSpec

from vocal_analyzer.storage import job_storage
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.events import JobEventBus

logger = logging.getLogger(__name__)

ANALYSIS_WORKERS_ENV_VAR: Final[str] = "VOCAL_ANALYZER_ANALYSIS_WORKERS"
DEFAULT_ANALYSIS_WORKERS: Final[int] = 2
_WorkerArgs = ParamSpec("_WorkerArgs")
analysis_resources: ContextVar[AnalysisResources] = ContextVar("analysis_app_resources")


class AnalysisResources:
    """Analysis dependencies and work owned by one app."""

    def __init__(self, job_store: JobStore | None, executor: Executor | None) -> None:
        self._job_store = job_store
        self._store_lock = Lock()
        self.executor = executor
        self.event_bus = JobEventBus()
        # The watchdog uses these pairs to distinguish queued work from stranded rows.
        self.submitted_attempts: set[tuple[str, int]] = set()
        self._shared_work: set[Future[None]] = set()
        self._submission_lock = Lock()
        self._draining = False

    @property
    def root(self) -> Path:
        """Resolve the data root before opening the database."""
        return job_storage.DEFAULT_ROOT if self._job_store is None else self._job_store.root

    @property
    def job_store(self) -> JobStore:
        with self._store_lock:
            if self._job_store is None:
                self._job_store = JobStore()
            return self._job_store

    @contextmanager
    def bind(self) -> Iterator[None]:
        token = analysis_resources.set(self)
        try:
            yield
        finally:
            analysis_resources.reset(token)

    def submit(
        self,
        shared_executor: Executor,
        worker: Callable[_WorkerArgs, None],
        /,
        *args: _WorkerArgs.args,
        **kwargs: _WorkerArgs.kwargs,
    ) -> None:
        worker = _bind_worker_context(worker)
        if self.executor is not None:
            self.executor.submit(worker, *args, **kwargs)
            return
        with self._submission_lock:
            if self._draining:
                raise RuntimeError("The app is shutting down analysis jobs.")
            future = shared_executor.submit(worker, *args, **kwargs)
            self._shared_work.add(future)
        future.add_done_callback(self._forget_shared_work)

    def _forget_shared_work(self, future: Future[None]) -> None:
        with self._submission_lock:
            self._shared_work.discard(future)

    def drain(self) -> None:
        if self.executor is not None:
            self.executor.shutdown(wait=True)
            return
        with self._submission_lock:
            self._draining = True
            pending = tuple(self._shared_work)
        wait(pending)


def _bind_worker_context(worker: Callable[_WorkerArgs, None]) -> Callable[_WorkerArgs, None]:
    """Carry the app's resources across the executor's thread boundary."""
    context = copy_context()

    def run(*args: _WorkerArgs.args, **kwargs: _WorkerArgs.kwargs) -> None:
        context.run(worker, *args, **kwargs)

    return run


def resolve_analysis_workers() -> int:
    """Resolve the analysis thread-pool size from the environment.

    Both uploaded jobs and (later) finalized realtime sessions submit
    analysis to this shared pool, so a deployment expecting concurrent
    live + upload use can raise the worker count via
    ``VOCAL_ANALYZER_ANALYSIS_WORKERS``. Unset, non-integer, or
    non-positive values fall back to ``DEFAULT_ANALYSIS_WORKERS`` rather
    than failing import.
    """
    raw = os.environ.get(ANALYSIS_WORKERS_ENV_VAR, "").strip()
    if not raw:
        return DEFAULT_ANALYSIS_WORKERS
    try:
        workers = int(raw)
    except ValueError:
        logger.warning(
            "Ignoring invalid %s=%r; expected a positive integer.",
            ANALYSIS_WORKERS_ENV_VAR,
            raw,
        )
        return DEFAULT_ANALYSIS_WORKERS
    if workers < 1:
        logger.warning(
            "Ignoring %s=%r; worker count must be >= 1.",
            ANALYSIS_WORKERS_ENV_VAR,
            raw,
        )
        return DEFAULT_ANALYSIS_WORKERS
    return workers
