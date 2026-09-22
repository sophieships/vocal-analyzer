"""Canonical schema freshness and HTTP adapter compatibility with FastAPI payloads."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from tests.test_web import test_api

client = test_api.client


def test_application_schema_matches_python_models():
    spec = importlib.util.spec_from_file_location(
        "contracts", "scripts/dump_application_contracts.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert json.loads(Path("web/app/application/schema.json").read_text()) == module.build_schema()


@pytest.mark.requires_node
def test_http_operations_accept_actual_api_payloads(client, tmp_path, monkeypatch):
    job_id = test_api._upload_with_analysis(client)
    paths = [
        "/config",
        "/ui/catalog",
        "/profiles",
        "/preferences",
        "/sessions?limit=50",
        f"/jobs/{job_id}",
        f"/sessions/{job_id}",
        f"/jobs/{job_id}/events",
    ]
    responses = {}
    for path in paths:
        response = client.get("/api/v1" + path)
        assert response.status_code == 200, response.text
        responses["/api/v1" + path] = response.text
    audio = client.head(f"/api/v1/sessions/{job_id}/audio")
    assert audio.status_code == 200
    with client.websocket_connect("/api/v1/realtime/ws") as socket:
        socket.send_json({"type": "start", "config": {"sample_rate_hz": 16000}})
        started = socket.receive_json()
        assert started["type"] == "started"
        socket.send_json({"type": "discard"})
        discarded = socket.receive_json()
        assert discarded["type"] == "discarded"
    fixture = tmp_path / "http.json"
    fixture.write_text(
        json.dumps({"jobId": job_id, "responses": responses, "liveMessages": [started, discarded]})
    )
    monkeypatch.setenv("VA_HTTP_FIXTURE", str(fixture))
    completed = subprocess.run(
        ["node_modules/.bin/tsx", "--test", "tests/test_web/application-contracts.test.ts"],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
