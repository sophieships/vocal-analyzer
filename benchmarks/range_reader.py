"""Seekable HTTP byte-range transport for corpus ZIP readers."""

from __future__ import annotations

import http.client
import io
import time
import urllib.error
import urllib.request

HTTP_TIMEOUT_S = 60
# A range response can drop mid-body. Retry the same range with a growing pause.
RANGE_ATTEMPTS = 4
RANGE_RETRY_DELAY_S = 2.0


class RangeReader(io.RawIOBase):
    """A seekable read-only file over an HTTP resource that serves byte ranges."""

    def __init__(self, url: str, size: int, *, tail: bytes = b"") -> None:
        self.url = url
        self.size = size
        self.position = 0
        self.tail = tail

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        self.position = base + offset
        return self.position

    def readinto(self, buffer: bytearray | memoryview) -> int:  # type: ignore[override]
        if self.position >= self.size or len(buffer) == 0:
            return 0
        end = min(self.size, self.position + len(buffer)) - 1
        tail_start = self.size - len(self.tail)
        if self.position >= tail_start:
            start = self.position - tail_start
            payload = self.tail[start : end + 1 - tail_start]
        else:
            payload = self._fetch(self.position, end)
        buffer[: len(payload)] = payload
        self.position += len(payload)
        return len(payload)

    def _fetch(self, start: int, end: int) -> bytes:
        request = urllib.request.Request(
            self.url,
            headers={
                "Range": f"bytes={start}-{end}",
                "User-Agent": "vocal-analyzer-benchmarks",
            },
        )
        expected_range = f"bytes {start}-{end}/{self.size}"
        expected_size = end - start + 1
        for attempt in range(1, RANGE_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:
                    if response.status != 206:
                        raise RuntimeError(
                            f"{self.url} ignored the range request (HTTP {response.status})"
                        )
                    actual_range = response.headers.get("Content-Range")
                    if actual_range != expected_range:
                        raise RuntimeError(
                            f"{self.url} returned {actual_range!r}, expected {expected_range!r}"
                        )
                    payload = response.read(expected_size + 1)
                    if len(payload) < expected_size:
                        raise http.client.IncompleteRead(payload, expected_size - len(payload))
                    if len(payload) > expected_size:
                        raise RuntimeError(f"{self.url} returned an oversized byte range")
                    return payload
            except (http.client.IncompleteRead, urllib.error.URLError, TimeoutError):
                if attempt == RANGE_ATTEMPTS:
                    raise
                time.sleep(RANGE_RETRY_DELAY_S * attempt)
        raise AssertionError("unreachable")
