"""Temporary upload storage shared by the web routes that accept audio files."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import AsyncIterator
from contextlib import suppress
from pathlib import Path

from fastapi import UploadFile

logger = logging.getLogger(__name__)

upload_dir = Path(tempfile.mkdtemp(prefix="vocal-analyzer-"))
UPLOAD_SIZE_LIMIT_BYTES = 500 * 1024 * 1024
UPLOAD_READ_CHUNK_BYTES = 1024 * 1024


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


async def iter_upload_chunks(upload: UploadFile) -> AsyncIterator[bytes]:
    """Yield upload chunks until EOF without blocking the event loop."""
    while True:
        chunk = await upload.read(UPLOAD_READ_CHUNK_BYTES)
        if not chunk:
            break
        yield chunk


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
    bytes_written = 0
    upload_too_large = False
    with destination.open("wb") as handle:
        async for chunk in iter_upload_chunks(upload):
            bytes_written += len(chunk)
            if bytes_written > limit:
                upload_too_large = True
                break
            handle.write(chunk)
    return upload_too_large
