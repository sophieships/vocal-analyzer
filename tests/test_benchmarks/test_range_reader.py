from __future__ import annotations

import http.client
import io

import pytest

from benchmarks import range_reader

URL = "https://example.test/archive.zip"
PAYLOAD = bytes(range(256)) * 4  # 1024 bytes, byte i holds i % 256


class Response(io.BytesIO):
    def __init__(self, body: bytes, content_range: str | None, status: int = 206) -> None:
        super().__init__(body)
        self.status = status
        self.headers = {} if content_range is None else {"Content-Range": content_range}


def _requested_range(request: object) -> tuple[int, int]:
    header = request.get_header("Range")  # type: ignore[attr-defined]
    start, end = (int(v) for v in header.removeprefix("bytes=").split("-"))
    return start, end


def _serve(monkeypatch: pytest.MonkeyPatch, respond) -> list[tuple[int, int]]:  # type: ignore[no-untyped-def]
    """Route urlopen to ``respond(call_number, start, end)``; return the ranges asked for."""
    requested: list[tuple[int, int]] = []

    def fake_urlopen(request: object, timeout: float) -> Response:
        start, end = _requested_range(request)
        requested.append((start, end))
        return respond(len(requested), start, end)

    monkeypatch.setattr(range_reader.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(range_reader.time, "sleep", lambda _seconds: None)
    return requested


def test_reads_the_requested_range(monkeypatch: pytest.MonkeyPatch) -> None:
    requested = _serve(
        monkeypatch,
        lambda _call, start, end: Response(PAYLOAD[start : end + 1], f"bytes {start}-{end}/1024"),
    )
    reader = range_reader.RangeReader(URL, len(PAYLOAD))
    reader.seek(100)
    buffer = bytearray(8)

    assert reader.readinto(buffer) == 8
    assert bytes(buffer) == bytes(range(100, 108))
    assert requested == [(100, 107)]
    assert reader.tell() == 108


def test_serves_the_tail_buffer_without_a_request(monkeypatch: pytest.MonkeyPatch) -> None:
    requested = _serve(monkeypatch, lambda *_args: pytest.fail("no request expected"))
    # The last 24 bytes of the resource are held locally (for example a ZIP's central directory).
    reader = range_reader.RangeReader(URL, len(PAYLOAD), tail=PAYLOAD[1000:])
    reader.seek(-10, io.SEEK_END)
    buffer = bytearray(16)

    assert reader.readinto(buffer) == 10
    assert bytes(buffer[:10]) == bytes(range(246, 256))
    assert requested == []


def test_fetches_a_read_that_starts_before_the_tail(monkeypatch: pytest.MonkeyPatch) -> None:
    requested = _serve(
        monkeypatch,
        lambda _call, start, end: Response(PAYLOAD[start : end + 1], f"bytes {start}-{end}/1024"),
    )
    reader = range_reader.RangeReader(URL, len(PAYLOAD), tail=PAYLOAD[1000:])
    reader.seek(990)
    buffer = bytearray(20)

    assert reader.readinto(buffer) == 20
    assert bytes(buffer) == bytes(range(222, 242))  # bytes 990 to 1009
    assert requested == [(990, 1009)]


def test_retries_a_range_that_drops_mid_body(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []

    def respond(call: int, start: int, end: int) -> Response:
        if call == 1:
            raise http.client.IncompleteRead(b"partial", 10)
        return Response(PAYLOAD[start : end + 1], f"bytes {start}-{end}/1024")

    _serve(monkeypatch, respond)
    monkeypatch.setattr(range_reader.time, "sleep", sleeps.append)
    reader = range_reader.RangeReader(URL, len(PAYLOAD))
    reader.seek(100)
    buffer = bytearray(8)

    assert reader.readinto(buffer) == 8
    assert bytes(buffer) == bytes(range(100, 108))
    assert sleeps == [2.0]


def test_retries_a_short_body(monkeypatch: pytest.MonkeyPatch) -> None:
    # The server closes cleanly after 5 of the 8 bytes; the reader must not hand back 5.
    def respond(call: int, start: int, end: int) -> Response:
        body = PAYLOAD[start : start + 5] if call == 1 else PAYLOAD[start : end + 1]
        return Response(body, f"bytes {start}-{end}/1024")

    requested = _serve(monkeypatch, respond)
    reader = range_reader.RangeReader(URL, len(PAYLOAD))
    reader.seek(100)
    buffer = bytearray(8)

    assert reader.readinto(buffer) == 8
    assert bytes(buffer) == bytes(range(100, 108))
    assert requested == [(100, 107), (100, 107)]


def test_gives_up_after_four_short_bodies(monkeypatch: pytest.MonkeyPatch) -> None:
    requested = _serve(
        monkeypatch,
        lambda _call, start, _end: Response(
            PAYLOAD[start : start + 3], f"bytes {start}-{start + 7}/1024"
        ),
    )
    reader = range_reader.RangeReader(URL, len(PAYLOAD))

    with pytest.raises(http.client.IncompleteRead):
        reader.readinto(bytearray(8))
    assert len(requested) == 4


@pytest.mark.parametrize(
    "content_range", ["bytes 0-7/1024", "bytes 101-107/1024", "bytes 100-108/1024"]
)
def test_refuses_a_different_content_range(
    monkeypatch: pytest.MonkeyPatch, content_range: str
) -> None:
    # Same length, other bytes: a server that ignores the start would hand back the wrong data.
    requested = _serve(
        monkeypatch, lambda _call, _start, _end: Response(PAYLOAD[0:8], content_range)
    )
    reader = range_reader.RangeReader(URL, len(PAYLOAD))
    reader.seek(100)

    with pytest.raises(RuntimeError, match="expected 'bytes 100-107/1024'"):
        reader.readinto(bytearray(8))
    assert requested == [(100, 107)]  # refused at once, not retried


def test_refuses_a_resource_of_another_size(monkeypatch: pytest.MonkeyPatch) -> None:
    requested = _serve(
        monkeypatch,
        lambda _call, start, end: Response(PAYLOAD[start : end + 1], f"bytes {start}-{end}/2048"),
    )
    reader = range_reader.RangeReader(URL, len(PAYLOAD))

    with pytest.raises(RuntimeError, match="returned 'bytes 0-7/2048'"):
        reader.readinto(bytearray(8))
    assert requested == [(0, 7)]


def test_refuses_an_oversized_body(monkeypatch: pytest.MonkeyPatch) -> None:
    requested = _serve(
        monkeypatch,
        lambda _call, start, end: Response(PAYLOAD[start : end + 5], f"bytes {start}-{end}/1024"),
    )
    reader = range_reader.RangeReader(URL, len(PAYLOAD))

    with pytest.raises(RuntimeError, match="oversized"):
        reader.readinto(bytearray(8))
    assert requested == [(0, 7)]


def test_refuses_a_full_response(monkeypatch: pytest.MonkeyPatch) -> None:
    requested = _serve(monkeypatch, lambda *_args: Response(PAYLOAD, None, status=200))
    reader = range_reader.RangeReader(URL, len(PAYLOAD))

    with pytest.raises(RuntimeError, match="HTTP 200"):
        reader.readinto(bytearray(8))
    assert requested == [(0, 7)]
