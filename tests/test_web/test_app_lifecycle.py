"""Lifecycle coverage for long-lived web maintenance tasks."""

from __future__ import annotations

import asyncio
import threading

from fastapi import FastAPI

from vocal_analyzer.web import app as web_app


def test_periodic_retention_starts_even_if_window_is_currently_zero() -> None:
    async def run() -> None:
        app = FastAPI()

        web_app._start_periodic_errored_job_prune(app, interval_seconds=3600)

        assert getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE, None) is not None
        await web_app._stop_periodic_errored_job_prune(app)

    asyncio.run(run())


def test_periodic_retention_start_is_single_flight() -> None:
    async def run() -> None:
        app = FastAPI()
        web_app._start_periodic_errored_job_prune(app, interval_seconds=3600)
        first = getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE)
        web_app._start_periodic_errored_job_prune(app, interval_seconds=3600)

        assert getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE) is first
        await web_app._stop_periodic_errored_job_prune(app)

    asyncio.run(run())


def test_periodic_retention_runs_after_interval(monkeypatch) -> None:
    async def run() -> None:
        app = FastAPI()
        ran = threading.Event()

        def mark_ran(*, should_stop) -> None:
            assert callable(should_stop)
            ran.set()

        monkeypatch.setattr(web_app, "prune_errored_jobs", mark_ran)

        web_app._start_periodic_errored_job_prune(app, interval_seconds=0)
        assert await asyncio.wait_for(asyncio.to_thread(ran.wait, 1), timeout=2)

        await web_app._stop_periodic_errored_job_prune(app)

    asyncio.run(run())


def test_periodic_retention_survives_unexpected_sweep_failure(
    monkeypatch, caplog
) -> None:
    async def run() -> None:
        app = FastAPI()
        recovered = threading.Event()
        calls = 0

        def flaky_prune(*, should_stop) -> None:
            assert callable(should_stop)
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("transient sweep failure")
            recovered.set()

        monkeypatch.setattr(web_app, "prune_errored_jobs", flaky_prune)

        web_app._start_periodic_errored_job_prune(app, interval_seconds=0)
        assert await asyncio.wait_for(asyncio.to_thread(recovered.wait, 1), timeout=2)
        await web_app._stop_periodic_errored_job_prune(app)

        assert calls >= 2
        assert getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE) is None

    asyncio.run(run())
    assert "the next scheduled run will retry" in caplog.text


def test_periodic_retention_does_not_block_the_event_loop(monkeypatch) -> None:
    async def run() -> None:
        app = FastAPI()
        started = threading.Event()
        release = threading.Event()

        def blocking_prune(*, should_stop) -> None:
            started.set()
            while not should_stop() and not release.wait(0.01):
                pass

        monkeypatch.setattr(web_app, "prune_errored_jobs", blocking_prune)
        web_app._start_periodic_errored_job_prune(app, interval_seconds=0)
        assert await asyncio.to_thread(started.wait, 1)

        # This callback can run only if the synchronous sweep is off the ASGI loop.
        await asyncio.wait_for(asyncio.sleep(0), timeout=0.1)
        release.set()
        await web_app._stop_periodic_errored_job_prune(app)

    asyncio.run(run())


def test_periodic_retention_shutdown_signals_and_joins_active_work(monkeypatch) -> None:
    async def run() -> None:
        app = FastAPI()
        started = threading.Event()
        stopped = threading.Event()

        def cooperative_prune(*, should_stop) -> None:
            started.set()
            while not should_stop():
                threading.Event().wait(0.01)
            stopped.set()

        monkeypatch.setattr(web_app, "prune_errored_jobs", cooperative_prune)
        web_app._start_periodic_errored_job_prune(app, interval_seconds=0)
        assert await asyncio.to_thread(started.wait, 1)
        task = getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE)

        await web_app._stop_periodic_errored_job_prune(app)

        assert task.done() and not task.cancelled()
        assert stopped.is_set()
        assert getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE) is None

    asyncio.run(run())
