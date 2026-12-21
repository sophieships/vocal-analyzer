"""Cancelled backup requests keep their worker's lock and staged archive alive."""

from __future__ import annotations

import asyncio
import threading

import pytest
from httpx import ASGITransport, AsyncClient

from tests.test_web.installed_backup_fixture import isolate, seed
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.storage.backup_archive import staging_directory
from vocal_analyzer.web import backup_api
from vocal_analyzer.web.app import create_app


@pytest.mark.parametrize("undo", [False, True])
def test_cancelled_backup_request_keeps_lock_until_journal_worker_exits(
    tmp_path, monkeypatch, undo
):
    installed = isolate(monkeypatch, tmp_path)
    seed(installed)
    app = create_app(job_store=installed.store)
    release_worker = threading.Event()

    async def exercise():
        loop = asyncio.get_running_loop()
        journal_boundary = asyncio.Event()

        def pause_worker():
            loop.call_soon_threadsafe(journal_boundary.set)
            assert release_worker.wait(timeout=5)

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as http:
            backup = await http.get("/api/v1/backup")
            assert backup.status_code == 200
            installed.store.delete("session1")
            files = {"file": ("backup.vab", backup.content)}
            if undo:
                assert (await http.post("/api/v1/backup/restore", files=files)).status_code == 200
                undo_journal = backup_api.undo_journal

                def gated_undo(*args):
                    pause_worker()
                    return undo_journal(*args)

                monkeypatch.setattr(backup_api, "undo_journal", gated_undo)
                operation = asyncio.create_task(http.post("/api/v1/backup/restore/undo"))
            else:
                write_journal = restore_journal.write_journal

                def gated_write(root, journal):
                    write_journal(root, journal)
                    if journal.status == "applying":
                        pause_worker()

                monkeypatch.setattr(restore_journal, "write_journal", gated_write)
                operation = asyncio.create_task(http.post("/api/v1/backup/restore", files=files))

            staging = staging_directory(installed.data)
            try:
                await asyncio.wait_for(journal_boundary.wait(), timeout=2)
                operation.cancel()
                export = await http.get("/api/v1/backup")
                restore = await http.post("/api/v1/backup/restore", files=files)
                assert [export.status_code, restore.status_code] == [409, 409]
                assert export.json()["code"] == restore.json()["code"] == "backup_busy"
                assert len(list(staging.iterdir())) == (0 if undo else 1)
            finally:
                release_worker.set()
                outcomes = await asyncio.gather(operation, return_exceptions=True)
            assert isinstance(outcomes[0], asyncio.CancelledError)

            # A sync undo can outlive the ASGI task; an export takes the lock
            # only after the worker has finished writing and passed through cleanup.
            acquired = await asyncio.to_thread(backup_api.backup_lock.acquire, timeout=2)
            assert acquired
            backup_api.backup_lock.release()
            assert list(staging.iterdir()) == []
            assert (await http.get("/api/v1/backup")).status_code == 200

    asyncio.run(exercise())
    restored = installed.store.get("session1")
    if undo:
        assert restored is None
        assert restore_journal.read_journal(installed.data) is None
    else:
        assert restored is not None and restored.label == "Morning"
        assert restore_journal.read_journal(installed.data).status == "applied"


def test_disconnected_export_drains_chunk_reader_before_cleanup(tmp_path, monkeypatch):
    path = tmp_path / "backup.vab"
    path.write_bytes(b"archive")
    release = threading.Event()

    async def exercise():
        loop = asyncio.get_running_loop()
        reading, disconnect = asyncio.Event(), asyncio.Event()
        backup_api.acquire_backup_lock()
        response = backup_api._StagedFileResponse(
            path, "backup.vab", backup_api.backup_lock.release
        )
        handle = response._handle
        read = handle.read

        def slow_read(size):
            loop.call_soon_threadsafe(reading.set)
            assert release.wait(timeout=3)
            return read(size)

        monkeypatch.setattr(handle, "read", slow_read)

        async def receive():
            await disconnect.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            pass

        stream = asyncio.create_task(
            response({"type": "http", "asgi": {"spec_version": "2.3"}}, receive, send)
        )
        try:
            await asyncio.wait_for(reading.wait(), timeout=1)
            disconnect.set()
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(stream), timeout=0.1)
            assert path.exists()
            assert not handle.closed
            assert backup_api.backup_lock.locked()
        finally:
            release.set()
            await asyncio.wait_for(stream, timeout=1)
        assert handle.closed
        assert not path.exists()
        assert not backup_api.backup_lock.locked()

    asyncio.run(exercise())


def test_export_releases_lock_even_when_unlink_fails(tmp_path, monkeypatch):
    path = tmp_path / "backup.vab"
    path.write_bytes(b"archive")
    backup_api.acquire_backup_lock()
    response = backup_api._StagedFileResponse(path, "backup.vab", backup_api.backup_lock.release)

    def fail_unlink(path):
        raise OSError("unlink failed")

    async def receive():
        await asyncio.Future()

    async def send(message):
        pass

    monkeypatch.setattr(backup_api, "discard_staged_archive", fail_unlink)
    try:
        with pytest.raises(OSError, match="unlink failed"):
            asyncio.run(response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send))
        assert response._handle.closed
        assert not backup_api.backup_lock.locked()
    finally:
        if backup_api.backup_lock.locked():
            backup_api.backup_lock.release()
