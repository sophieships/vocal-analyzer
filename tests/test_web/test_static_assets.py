"""Static asset coverage for browser-only realtime files."""

from __future__ import annotations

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


def test_mic_capture_worklet_stays_self_contained() -> None:
    source = (STATIC_DIR / "mic-capture-worklet.js").read_text()

    assert "document" not in source
    assert "window" not in source
    assert "fetch(" not in source
    assert "WebSocket" not in source
    assert "postMessage(" in source
    assert "[packet.buffer]" in source
