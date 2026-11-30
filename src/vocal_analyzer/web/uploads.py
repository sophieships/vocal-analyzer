"""Temporary upload storage shared by the web routes that accept audio files."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO

from fastapi import Request, UploadFile
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

upload_dir = Path(tempfile.mkdtemp(prefix="vocal-analyzer-"))
UPLOAD_SIZE_LIMIT_BYTES = 500 * 1024 * 1024
UPLOAD_READ_CHUNK_BYTES = 1024 * 1024
_DISCONNECTED = "vocal_analyzer.disconnected"


def remove_upload_dir() -> None:
    """Delete leftover upload files and the upload directory itself."""
    if upload_dir.exists():
        for leftover_path in upload_dir.iterdir():
            if leftover_path.is_file():
                safe_unlink(leftover_path)
        with suppress(OSError):
            upload_dir.rmdir()


def safe_unlink(path: Path) -> None:
    """Best-effort file deletion that never crashes request handling.

    A failure here means a temporary upload artifact is leaking on the
    filesystem — that's a real resource leak (disk fill, eventual
    write failures), not a cosmetic warning. Logged at error level so
    it surfaces in monitoring; the call is still best-effort because
    raising during cleanup would cascade into the request handler.
    """
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.error("Failed to remove temporary file %s.", path, exc_info=True)


async def save_bounded_upload(
    upload: UploadFile, destination: Path, *, limit: int | None = None
) -> bool:
    """Persist an upload while enforcing ``limit`` bytes, ``UPLOAD_SIZE_LIMIT_BYTES`` when
    ``limit`` is ``None``.

    Returns ``True`` when the upload exceeded the limit.
    Cleanup is left to the caller so every route can map the outcome to its
    own structured API error envelope after the file handle has closed.
    """
    limit = UPLOAD_SIZE_LIMIT_BYTES if limit is None else limit
    write_task = asyncio.create_task(
        asyncio.to_thread(_write_bounded_upload, upload.file, destination, limit)
    )
    try:
        return await asyncio.shield(write_task)
    except asyncio.CancelledError:
        # Cleanup closes the upload and removes the destination, so it must wait for
        # the writer thread even when the request is cancelled again meanwhile.
        while not write_task.done():
            with suppress(asyncio.CancelledError):
                await asyncio.wait({write_task})
        raise


class DisconnectRecorder:
    """Note in the request scope when the server reports ``http.disconnect``.

    Each ``@app.middleware("http")`` layer relays ``receive`` through a task group, so the
    message takes several event-loop turns to reach a route. Upload staging cancels its
    pending receive once the write ends, which can drop a message still on its way, so it
    reads this note instead. Install it outside every such layer.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        disconnected = scope[_DISCONNECTED] = asyncio.Event()

        async def recording_receive() -> Message:
            message = await receive()
            if message["type"] == "http.disconnect":
                disconnected.set()
            return message

        await self.app(scope, recording_receive, send)


async def stage_job_upload(request: Request, file: UploadFile, audio_path: Path) -> bool:
    # Multipart parsing consumed the request body, so a pending receive returns only when the
    # client disconnects; the server has to be asked for that message to report it.
    watch = asyncio.ensure_future(request.receive())
    try:
        try:
            too_large = await save_bounded_upload(file, audio_path)
        finally:
            await file.close()
    finally:
        watch.cancel()
        await asyncio.gather(watch, return_exceptions=True)

    if request.scope[_DISCONNECTED].is_set():
        raise ClientDisconnect
    return too_large


def _write_bounded_upload(source: BinaryIO, destination: Path, limit: int) -> bool:
    bytes_written = 0
    with destination.open("wb") as handle:
        while chunk := source.read(UPLOAD_READ_CHUNK_BYTES):
            bytes_written += len(chunk)
            if bytes_written > limit:
                return True
            handle.write(chunk)
    return False
