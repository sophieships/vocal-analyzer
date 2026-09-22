"""Serving and behavior checks for the typed realtime browser modules."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web.app import STATIC_DIR, create_app


def test_realtime_capture_worklet_is_served() -> None:
    assets = list((STATIC_DIR / "assets").glob("mic-capture-worklet-*.js"))
    assert assets, "Build the web UI before running serving checks."
    with TestClient(create_app()) as client:
        for asset in assets:
            response = client.get("/" + asset.relative_to(STATIC_DIR).as_posix())
            assert response.status_code == 200
            assert "javascript" in response.headers["content-type"]
            assert "mic-capture-processor" in response.text


def test_realtime_application_entrypoint_is_served() -> None:
    with TestClient(create_app()) as client:
        shell = client.get("/")
        assert shell.status_code == 200
        entries = re.findall(
            r'<script\b(?=[^>]*\btype="module")[^>]*\bsrc="([^"?#]+\.js)"',
            shell.text,
        )
        assert entries
        for path in entries:
            response = client.get(path)
            assert response.status_code == 200, path
            assert "javascript" in response.headers["content-type"], path
            assert response.text, path


@pytest.mark.requires_node
def test_realtime_typed_modules() -> None:
    result = subprocess.run(
        ["node", "--test", "tests/test_web/realtime-ui.test.mjs"],
        capture_output=True, text=True, timeout=60, cwd=Path.cwd(),
    )
    assert result.returncode == 0, result.stdout + result.stderr
