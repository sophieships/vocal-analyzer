import base64
import json
import sys
import wave
from io import BytesIO
from math import sqrt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.storage.jobs import Job, JobStore
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.app import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "jobs")
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    report = json.loads((Path(__file__).parents[1] / "fixtures/web/speech_report.json").read_text())
    store.create(Job.new(id="take", label="Take").with_updates(status="done", result=report))
    report["analysis"]["formants"] = {}
    store.create(
        Job.new(id="no-formants", label="Empty").with_updates(status="done", result=report)
    )
    return TestClient(create_app())


def test_target_sketch(client):
    pytest.importorskip("klattwerk")
    pitch = client.get("/api/v1/targets").json()["targets"]["pitch"]
    response = client.post("/api/v1/synthesis/sketch", json={"kind": "target", "duration_s": 0.8})
    assert response.status_code == 200
    payload = response.json()
    assert payload["params"]["f0_hz"] == sqrt(pitch["low"] * pitch["high"])
    with wave.open(BytesIO(base64.b64decode(payload["wav_base64"]))) as wav:
        assert abs(wav.getnframes() / wav.getframerate() - 0.8) < 0.05


def test_take_sketch(client):
    pytest.importorskip("klattwerk")
    stored = analysis_runtime._load_saved_session("take").result["analysis"]
    response = client.post("/api/v1/synthesis/sketch", json={"kind": "take", "session_id": "take"})
    assert response.status_code == 200
    params = response.json()["params"]
    assert params["f0_hz"] == stored["pitch"]["median"]
    assert params["formants_hz"][:3] == [
        stored["formants"]["whole_recording"][f"f{i}_median"] for i in (1, 2, 3)
    ]


@pytest.mark.parametrize(
    "session_id,status,code",
    [
        ("no-formants", 422, "sketch_unavailable"),
        ("unknown", 404, "session_not_found"),
    ],
)
def test_take_unavailable(client, session_id, status, code):
    response = client.post(
        "/api/v1/synthesis/sketch", json={"kind": "take", "session_id": session_id}
    )
    assert response.status_code == status
    assert response.json()["code"] == code
    if session_id == "no-formants":
        assert (
            response.json()["message"] == "Voiced pitch and whole-recording formants are required"
        )


def test_synthesis_unavailable(client, monkeypatch):
    monkeypatch.setitem(sys.modules, "klattwerk", None)
    response = client.post("/api/v1/synthesis/sketch", json={"kind": "target"})
    assert response.status_code == 503
    assert response.json()["code"] == "synthesis_unavailable"
    assert "klattwerk is unavailable" in response.json()["message"]


@pytest.mark.parametrize(
    "payload", [{"kind": "take"}, {"kind": "take", "session_id": "take", "vowel": "a"}]
)
def test_invalid_take(client, payload):
    response = client.post("/api/v1/synthesis/sketch", json=payload)
    assert response.status_code == 422
