from __future__ import annotations

import http.client
import json
from pathlib import Path

import pytest

from vocal_analyzer.web.app import create_app


def test_committed_openapi_matches_app_schema() -> None:
    committed = json.loads(Path("docs/api/openapi.json").read_text())

    assert committed == create_app().openapi()


def test_openapi_documents_v1_paths_only() -> None:
    schema = create_app().openapi()
    paths = set(schema["paths"])

    assert "/api/v1/health" in paths
    assert "/api/health" not in paths
    assert all(path.startswith("/api/v1/") for path in paths if path.startswith("/api/"))


@pytest.mark.parametrize(
    ("path", "method", "status"),
    [
        ("/api/v1/jobs/{job_id}/analyze", "post", "202"),
        ("/api/v1/references/{name}", "delete", "204"),
        ("/api/v1/sessions/{session_id}", "delete", "204"),
    ],
)
def test_openapi_declares_one_success_status(path: str, method: str, status: str) -> None:
    responses = create_app().openapi()["paths"][path][method]["responses"]

    assert {code for code in responses if code.startswith("2")} == {status}


@pytest.mark.parametrize(
    ("status", "phrase", "description"),
    [
        (413, "Content Too Large", "Request Entity Too Large"),
        (422, "Unprocessable Content", "Validation Error"),
    ],
)
def test_response_descriptions_ignore_python_status_phrases(
    monkeypatch: pytest.MonkeyPatch, status: int, phrase: str, description: str
) -> None:
    monkeypatch.setitem(http.client.responses, status, phrase)
    schema = create_app().openapi()
    descriptions = [
        response["description"]
        for path in schema["paths"].values()
        for operation in path.values()
        for code, response in operation.get("responses", {}).items()
        if code == str(status)
    ]

    assert descriptions
    for actual in descriptions:
        assert actual == description


def test_validation_schema_matches_wire_envelope() -> None:
    from fastapi.testclient import TestClient

    from vocal_analyzer.web.errors import ApiErrorEnvelope

    app = create_app()
    schema = app.openapi()
    declared = schema["components"]["schemas"]["ApiErrorEnvelope"]
    assert declared == ApiErrorEnvelope.model_json_schema()
    count = 0
    for path in schema["paths"].values():
        for operation in path.values():
            response = operation.get("responses", {}).get("422")
            if response:
                count += 1
                assert response["content"]["application/json"]["schema"] == {
                    "$ref": "#/components/schemas/ApiErrorEnvelope"
                }
    assert count > 0
    response = TestClient(app).get("/api/v1/sessions?limit=invalid")
    assert response.status_code == 422
    payload = response.json()
    assert set(declared["required"]) <= payload.keys()
    assert payload.keys() <= declared["properties"].keys()
    assert ApiErrorEnvelope.model_validate(payload).code == "validation_failed"
