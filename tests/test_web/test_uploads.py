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


def test_health_responds_while_upload_write_waits(client, monkeypatch):
    write_started = threading.Event()
    release_write = threading.Event()
    real_open = Path.open
    jobs_dir = analysis_runtime._get_job_store().jobs_dir

    @contextmanager
    def gated_writer(handle):
        def write(chunk):
            write_started.set()
            assert release_write.wait(timeout=5), "the health request could not release the write"
            return handle.write(chunk)

        with handle:
            yield SimpleNamespace(write=write)

    def open_upload(path, mode="r", *args, **kwargs):
        handle = real_open(path, mode, *args, **kwargs)
        if mode == "wb" and path.is_relative_to(jobs_dir) and path.suffix == ".wav":
            return gated_writer(handle)
        return handle

    monkeypatch.setattr(Path, "open", open_upload)
    monkeypatch.setattr(analysis_runtime, "_submit_analysis", lambda *args, **kwargs: None)

    with ThreadPoolExecutor(max_workers=1) as executor:
        upload = executor.submit(_upload, client)
        try:
            assert write_started.wait(timeout=5)
            health = client.get("/api/v1/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"
        finally:
            release_write.set()

        assert upload.result(timeout=5).status_code == 200
