"""Static asset coverage for browser-only realtime files."""

from __future__ import annotations

import struct
from pathlib import Path

from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_mic_capture_worklet_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/mic-capture-worklet.js")

    assert response.status_code == 200
    assert "MicCaptureProcessor" in response.text
    assert "registerProcessor('mic-capture-processor'" in response.text


def test_favicon_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/favicon.ico")

    assert response.status_code == 200
    assert response.content[:4] == b"\x00\x00\x01\x00"


def test_favicon_contains_common_browser_sizes() -> None:
    data = (STATIC_DIR / "favicon.ico").read_bytes()
    reserved, image_type, image_count = struct.unpack_from("<HHH", data, 0)

    assert (reserved, image_type) == (0, 1)
    assert image_count == 6

    sizes: list[int] = []
    for index in range(image_count):
        entry_offset = 6 + (16 * index)
        width = data[entry_offset] or 256
        height = data[entry_offset + 1] or 256
        bit_count = struct.unpack_from("<H", data, entry_offset + 6)[0]
        image_size = struct.unpack_from("<I", data, entry_offset + 8)[0]
        image_offset = struct.unpack_from("<I", data, entry_offset + 12)[0]

        assert width == height
        assert bit_count == 32
        assert data[image_offset : image_offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert image_size > 0
        sizes.append(width)

    assert sizes == [16, 32, 48, 64, 128, 256]


def test_favicon_svg_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/favicon.svg")

    assert response.status_code == 200
    assert "<svg" in response.text
    assert "linearGradient" in response.text


def test_apple_touch_icon_is_served_as_static_asset() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/apple-touch-icon.png")

    assert response.status_code == 200
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_static_index_references_icon_family() -> None:
    source = (STATIC_DIR / "index.html").read_text()

    assert '<link rel="icon" href="favicon.svg" type="image/svg+xml">' in source
    assert '<link rel="icon" href="favicon.ico" sizes="any" type="image/x-icon">' in source
    assert '<link rel="apple-touch-icon" href="apple-touch-icon.png">' in source
    assert '<meta name="theme-color" content="#0F1117">' in source


def test_static_index_shows_header_logo() -> None:
    source = (STATIC_DIR / "index.html").read_text()

    assert '<img class="header-logo" src="favicon.svg"' in source


def test_mic_capture_worklet_stays_self_contained() -> None:
    source = (STATIC_DIR / "mic-capture-worklet.js").read_text()

    assert "document" not in source
    assert "window" not in source
    assert "fetch(" not in source
    assert "WebSocket" not in source
    assert "postMessage(" in source
    assert "[packet.buffer]" in source
