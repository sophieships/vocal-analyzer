"""Fake urllib responses for downloader tests."""

from __future__ import annotations


class AudioResponse:
    def __init__(
        self,
        payload: bytes,
        *,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._payload = payload
        self._cursor = 0
        self._url = url
        self.headers = headers or {}

    def __enter__(self) -> AudioResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            size = len(self._payload) - self._cursor
        chunk = self._payload[self._cursor : self._cursor + size]
        self._cursor += len(chunk)
        return chunk

    def geturl(self) -> str:
        return self._url
