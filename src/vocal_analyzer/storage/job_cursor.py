"""Value cursors for paging job lists newest first."""

from __future__ import annotations

from base64 import urlsafe_b64decode, urlsafe_b64encode


def encode_cursor(created_at: str, job_id: str) -> str:
    """Encode a stable value cursor for descending job lists."""
    token = f"{created_at}|{job_id}".encode()
    return urlsafe_b64encode(token).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """Decode a cursor produced by :func:`encode_cursor`."""
    padded = cursor + ("=" * (-len(cursor) % 4))
    created_at, job_id = urlsafe_b64decode(padded.encode()).decode().split("|", 1)
    return created_at, job_id
