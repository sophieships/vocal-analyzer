"""Static/integration coverage for realtime browser assets."""

from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app

STATIC_DIR = Path("src/vocal_analyzer/web/static")


@pytest.mark.parametrize(
    "asset",
    [
        "mic-capture-worklet.js",
        "realtime-client.js",
        "realtime-dashboard.js",
    ],
)
def test_realtime_static_assets_are_served(asset: str) -> None:
    with TestClient(create_app()) as client:
        response = client.get(f"/{asset}")

    assert response.status_code == 200
    assert response.text


def test_realtime_static_assets_are_referenced_in_load_order() -> None:
    html = (STATIC_DIR / "index.html").read_text()

    assert 'src="realtime-client.js"' in html
    assert 'src="realtime-dashboard.js"' in html
    assert html.index('src="realtime-client.js"') < html.index('src="realtime-dashboard.js"')
    assert html.index('src="realtime-dashboard.js"') < html.index('src="app.js"')


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required")
def test_api_client_generates_same_origin_realtime_websocket_url() -> None:
    source = (STATIC_DIR / "api-client.js").read_text()
    script = textwrap.dedent(
        f"""
        globalThis.window = {{
          location: {{
            protocol: 'https:',
            host: 'localhost:8642',
          }},
        }};
        {source}
        console.log(JSON.stringify({{
          ws: window.apiClient.realtimeWebSocket(),
          upload: window.apiClient.uploadAnalysis(),
        }}));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout)

    assert result["ws"] == "wss://localhost:8642/api/v1/realtime/ws"
    assert result["upload"] == "/api/v1/jobs"


def test_upload_only_flow_remains_referenced() -> None:
    source = (STATIC_DIR / "app.js").read_text()

    assert "uploadBtn.addEventListener('click', triggerUpload)" in source
    assert "emptyUploadBtn.addEventListener('click', triggerUpload)" in source
    assert "window.apiClient.uploadAnalysis()" in source
    assert "appendSettingsToFormData(formData)" in source


def test_mobile_header_controls_have_realtime_overflow_guard() -> None:
    source = (STATIC_DIR / "app.css").read_text()

    assert "@media (max-width: 620px)" in source
    assert ".header {" in source
    assert "flex-wrap: wrap;" in source
    assert ".upload-area {" in source
    assert "flex: 1 1 100%;" in source
    assert ".status-text {" in source
    assert "overflow-wrap: anywhere;" in source
