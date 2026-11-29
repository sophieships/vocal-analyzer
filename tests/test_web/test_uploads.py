"""Request concurrency during audio uploads."""

from __future__ import annotations

import asyncio
import io
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from tests.helpers.web_api import _upload
from vocal_analyzer.web import analysis_runtime, uploads


def test_cancelled_upload_returns_only_after_the_writer_exits(tmp_path):
    read_started = threading.Event()
    release_read = threading.Event()

    class GatedSource(io.BytesIO):
        def read(self, size=-1):
            read_started.set()
            assert release_read.wait(timeout=5)
            return super().read(size)

    destination = tmp_path / "take.wav"

    async def cancel_twice_while_writing():
        upload = SimpleNamespace(file=GatedSource(b"abc"))
        task = asyncio.create_task(uploads.save_bounded_upload(upload, destination, limit=10))
        assert await asyncio.to_thread(read_started.wait, 5)
        for _ in range(2):
            task.cancel()
            for _ in range(5):
                await asyncio.sleep(0)
        ended_while_writer_blocked = task.done()
        release_read.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        return ended_while_writer_blocked

    assert asyncio.run(cancel_twice_while_writing()) is False
    assert destination.read_bytes() == b"abc"


@pytest.fixture
def blocked_upload(analysis_store, monkeypatch):
    write_started = threading.Event()
    release_write = threading.Event()
    paths: list[Path] = []
    real_open = Path.open

    @contextmanager
    def gated_writer(handle, path):
        def write(chunk):
            written = handle.write(chunk)
            handle.flush()
            paths.append(path)
            write_started.set()
            assert release_write.wait(timeout=10), "the test did not release the write"
            return written

        with handle:
            yield SimpleNamespace(write=write)

    def open_upload(path, mode="r", *args, **kwargs):
        handle = real_open(path, mode, *args, **kwargs)
        if mode == "wb" and path.is_relative_to(analysis_store.jobs_dir) and path.suffix == ".wav":
            return gated_writer(handle, path)
        return handle

    monkeypatch.setattr(Path, "open", open_upload)
    return SimpleNamespace(started=write_started, release=release_write, paths=paths)


def test_health_responds_while_upload_write_waits(client, analysis_executor, blocked_upload):
    analysis_executor.run = None

    with ThreadPoolExecutor(max_workers=1) as executor:
        upload = executor.submit(_upload, client)
        try:
            assert blocked_upload.started.wait(timeout=5)
            health = client.get("/api/v1/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"
        finally:
            blocked_upload.release.set()

        assert upload.result(timeout=5).status_code == 200


@pytest.mark.parametrize("cancel_request", [False, True], ids=["disconnect", "cancellation"])
def test_interrupted_upload_discards_staged_job(
    client, analysis_store, analysis_executor, blocked_upload, cancel_request
):
    submitted = []
    analysis_executor.run = lambda _fn, job_id, *args, **kwargs: submitted.append(job_id)

    async def upload_and_interrupt():
        disconnect_sent = asyncio.Event()
        disconnect_received = asyncio.Event()

        async def app(scope, receive, send):
            body_complete = False

            async def receive_with_disconnect():
                nonlocal body_complete
                if body_complete:
                    await disconnect_sent.wait()
                    disconnect_received.set()
                    return {"type": "http.disconnect"}
                message = await receive()
                body_complete = not message.get("more_body", False)
                return message

            await client.app(scope, receive_with_disconnect, send)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=client.base_url) as http:
            request = asyncio.create_task(
                http.post(
                    "/api/v1/jobs", files={"file": ("take.wav", b"RIFF....WAVE", "audio/wav")}
                )
            )
            try:
                assert await asyncio.to_thread(blocked_upload.started.wait, 5)
                (audio_path,) = blocked_upload.paths
                job_id = audio_path.parent.name

                if cancel_request:
                    assert request.cancel()
                    await asyncio.sleep(0)
                else:
                    disconnect_sent.set()
                    await asyncio.wait_for(disconnect_received.wait(), timeout=5)
                assert not request.done()
                assert analysis_store.get(job_id) is not None
                assert audio_path.is_file()
            finally:
                blocked_upload.release.set()
                if cancel_request:
                    with pytest.raises(asyncio.CancelledError):
                        await asyncio.wait_for(request, timeout=5)
                    assert request.cancelled()
                else:
                    await asyncio.wait_for(request, timeout=5)

        assert analysis_store.get(job_id) is None
        assert not audio_path.exists()
        assert submitted == []

    asyncio.run(upload_and_interrupt())


def test_a_disconnect_still_on_its_way_when_the_write_ends_discards_the_job(
    client, analysis_store, analysis_executor, blocked_upload, monkeypatch
):
    """The server reports the disconnect, and the write ends before the message reaches the
    route. One layer holds the message here until staging gives up on it, as the task-group
    relay of an ``@app.middleware`` layer does for a few event-loop turns."""
    submitted = []
    analysis_executor.run = lambda _fn, job_id, *args, **kwargs: submitted.append(job_id)
    relay = analysis_runtime.AnalysisResourcesMiddleware.__call__

    async def relay_holding_disconnect(self, scope, receive, send):
        async def receive_held():
            message = await receive()
            if message["type"] == "http.disconnect":
                blocked_upload.release.set()
                await asyncio.Event().wait()
            return message

        await relay(self, scope, receive_held, send)

    monkeypatch.setattr(
        analysis_runtime.AnalysisResourcesMiddleware, "__call__", relay_holding_disconnect
    )

    async def upload_then_disconnect():
        async def server(scope, receive, send):
            body_complete = False

            async def receive_then_disconnect():
                nonlocal body_complete
                if body_complete:
                    assert await asyncio.to_thread(blocked_upload.started.wait, 5)
                    return {"type": "http.disconnect"}
                message = await receive()
                body_complete = not message.get("more_body", False)
                return message

            await client.app(scope, receive_then_disconnect, send)

        async with AsyncClient(
            transport=ASGITransport(app=server), base_url=client.base_url
        ) as http:
            return await asyncio.wait_for(
                http.post(
                    "/api/v1/jobs", files={"file": ("take.wav", b"RIFF....WAVE", "audio/wav")}
                ),
                timeout=10,
            )

    response = asyncio.run(upload_then_disconnect())

    (audio_path,) = blocked_upload.paths
    assert response.status_code == 204
    assert analysis_store.get(audio_path.parent.name) is None
    assert not audio_path.exists()
    assert submitted == []
