"""Cancellation keeps worker-owned resources alive until the work is finished."""

import asyncio
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import anyio
import pytest
from httpx import ASGITransport, AsyncClient

from tests.helpers.web_api import _seed_job
from vocal_analyzer.web import job_maintenance, jobs_api


def test_cancel_scope_drains_worker_and_discards_result_off_loop():
    from vocal_analyzer.web.thread_work import finish_on_cancel

    async def exercise():
        loop = asyncio.get_running_loop()
        entered = asyncio.Event()
        release = threading.Event()
        calls = []

        def operation():
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(timeout=3)
            calls.append("worker finished")
            return "staged file"

        def discard(result):
            calls.append((result, threading.get_ident()))

        scope = anyio.CancelScope()

        async def request():
            with scope:
                await finish_on_cancel(asyncio.to_thread(operation), discard=discard)

        task = asyncio.create_task(request())
        try:
            await asyncio.wait_for(entered.wait(), timeout=1)
            scope.cancel()
            await asyncio.sleep(0)
            assert not task.done()
            assert calls == []
        finally:
            release.set()
            await asyncio.wait_for(task, timeout=1)
        assert calls[0] == "worker finished"
        assert calls[1][0] == "staged file"
        assert calls[1][1] != threading.get_ident()
        assert scope.cancelled_caught

    asyncio.run(exercise())


@pytest.mark.parametrize("route", ["upload", "retry"])
def test_sqlite_writer_reservation_leaves_health_responsive(
    client, analysis_store, analysis_executor, monkeypatch, route
):
    if route == "retry":
        _seed_job("held", status="held")
    analysis_executor.run = None
    reserved, writing, release, released = (threading.Event() for _ in range(4))
    method = "create" if route == "upload" else "advance"
    write = getattr(analysis_store, method)

    def reserve_writer():
        with sqlite3.connect(analysis_store.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            reserved.set()
            release.wait(timeout=3)
        released.set()

    def write_while_reserved(*args, **kwargs):
        writing.set()
        return write(*args, **kwargs)

    async def exercise():
        async with AsyncClient(
            transport=ASGITransport(app=client.app), base_url=client.base_url
        ) as http:
            request = (
                http.post("/api/v1/jobs", files={"file": ("voice.wav", b"RIFF")})
                if route == "upload"
                else http.post("/api/v1/jobs/held/analyze")
            )
            pending = asyncio.create_task(request)
            try:
                assert await asyncio.to_thread(writing.wait, timeout=1)
                health = await asyncio.wait_for(http.get("/api/v1/health"), timeout=0.5)
                assert health.json()["status"] == "ok"
                assert not released.is_set()
                assert not pending.done()
            finally:
                release.set()
                response = await pending
            assert response.status_code == (200 if route == "upload" else 202)
            job = analysis_store.get(response.json()["job_id"])
            assert (job.status, job.attempt) == ("queued", 1)

    monkeypatch.setattr(analysis_store, method, write_while_reserved)
    with ThreadPoolExecutor(max_workers=1) as executor:
        writer = executor.submit(reserve_writer)
        assert reserved.wait(timeout=1)
        asyncio.run(exercise())
        writer.result()


@pytest.mark.parametrize("route", ["watchdog", "suffix"])
def test_slow_job_preflight_leaves_health_responsive(client, analysis_executor, monkeypatch, route):
    analysis_executor.run = None
    entered, release, released = (threading.Event() for _ in range(3))
    owner, name = (
        (job_maintenance, "expire_jobs")
        if route == "watchdog"
        else (jobs_api, "require_audio_suffix")
    )
    operation = getattr(owner, name)

    def slow_operation(*args, **kwargs):
        entered.set()
        release.wait(timeout=3)
        released.set()
        return operation(*args, **kwargs)

    async def exercise():
        async with AsyncClient(
            transport=ASGITransport(app=client.app), base_url=client.base_url
        ) as http:
            request = (
                http.get("/api/v1/jobs")
                if route == "watchdog"
                else http.post("/api/v1/jobs", files={"file": ("voice.wav", b"RIFF")})
            )
            pending = asyncio.create_task(request)
            try:
                assert await asyncio.to_thread(entered.wait, timeout=1)
                health = await asyncio.wait_for(http.get("/api/v1/health"), timeout=0.5)
                assert health.json()["status"] == "ok"
                assert not released.is_set()
                assert not pending.done()
            finally:
                release.set()
                response = await pending
            assert response.status_code == 200

    monkeypatch.setattr(owner, name, slow_operation)
    asyncio.run(exercise())
