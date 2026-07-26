"""Lifecycle coverage for long-lived web maintenance tasks."""

from __future__ import annotations

import asyncio

from fastapi import FastAPI

from vocal_analyzer.cli.config import UserConfig
from vocal_analyzer.web import app as web_app


def test_periodic_retention_is_disabled_with_zero_window(monkeypatch) -> None:
    async def run() -> None:
        app = FastAPI()
        monkeypatch.setattr(
            web_app,
            "load_config",
            lambda: UserConfig(errored_job_retention_days=0),
        )

        web_app._start_periodic_errored_job_prune(app, interval_seconds=0)

        assert getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE, None) is None

    asyncio.run(run())


def test_periodic_retention_start_is_single_flight(monkeypatch) -> None:
    async def run() -> None:
        app = FastAPI()
        monkeypatch.setattr(
            web_app,
            "load_config",
            lambda: UserConfig(errored_job_retention_days=14),
        )

        web_app._start_periodic_errored_job_prune(app, interval_seconds=3600)
        first = getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE)
        web_app._start_periodic_errored_job_prune(app, interval_seconds=3600)

        assert getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE) is first
        await web_app._stop_periodic_errored_job_prune(app)

    asyncio.run(run())


def test_periodic_retention_runs_after_interval(monkeypatch) -> None:
    async def run() -> None:
        app = FastAPI()
        ran = asyncio.Event()
        monkeypatch.setattr(
            web_app,
            "load_config",
            lambda: UserConfig(errored_job_retention_days=14),
        )
        monkeypatch.setattr(web_app, "prune_errored_jobs", ran.set)

        web_app._start_periodic_errored_job_prune(app, interval_seconds=0)
        await asyncio.wait_for(ran.wait(), timeout=1)

        await web_app._stop_periodic_errored_job_prune(app)

    asyncio.run(run())


def test_periodic_retention_survives_unexpected_sweep_failure(
    monkeypatch, caplog
) -> None:
    async def run() -> None:
        app = FastAPI()
        recovered = asyncio.Event()
        calls = 0

        def flaky_prune() -> None:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("transient sweep failure")
            recovered.set()

        monkeypatch.setattr(
            web_app,
            "load_config",
            lambda: UserConfig(errored_job_retention_days=14),
        )
        monkeypatch.setattr(web_app, "prune_errored_jobs", flaky_prune)

        web_app._start_periodic_errored_job_prune(app, interval_seconds=0)
        await asyncio.wait_for(recovered.wait(), timeout=1)
        await web_app._stop_periodic_errored_job_prune(app)

        assert calls >= 2
        assert getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE) is None

    asyncio.run(run())
    assert "the next scheduled run will retry" in caplog.text


def test_periodic_retention_shutdown_cancels_and_joins(monkeypatch) -> None:
    async def run() -> None:
        app = FastAPI()
        monkeypatch.setattr(
            web_app,
            "load_config",
            lambda: UserConfig(errored_job_retention_days=14),
        )
        web_app._start_periodic_errored_job_prune(app, interval_seconds=3600)
        task = getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE)

        await web_app._stop_periodic_errored_job_prune(app)

        assert task.cancelled()
        assert getattr(app.state, web_app._ERRORED_JOB_SWEEP_TASK_STATE) is None

    asyncio.run(run())
