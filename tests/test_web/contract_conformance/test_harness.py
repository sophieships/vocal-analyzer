"""Check serialization and the oracle's distinction between failures and known pins."""

import ast
from datetime import timedelta

import httpx
import pytest
from fastapi.responses import JSONResponse

from ._harness import NOT_SET, PinnedDefectError, body_is_invalid, check_case, operations


def operation(method, path):
    return next(op for op in operations() if op.method.upper() == method and op.path == path)


@pytest.mark.parametrize(
    "status,deliberate,classes",
    [
        (503, True, {"undeclared-status"}),
        (503, False, {"server-error", "undeclared-status"}),
        (500, True, {"server-error", "undeclared-status"}),
        (500, False, {"server-error", "undeclared-status"}),
    ],
)
def test_error_provenance(client, status, deliberate, classes):
    from vocal_analyzer.web.errors import ApiError, RaisedApiError

    async def endpoint():
        if deliberate:
            raise RaisedApiError(
                ApiError(code="test_unavailable", message="Unavailable", status=status)
            )
        return JSONResponse(
            {"code": "test_unavailable", "message": "Unavailable", "error": "Unavailable"},
            status_code=status,
        )

    from fastapi.routing import APIRoute

    client.app.router.routes.insert(0, APIRoute("/api/v1/health", endpoint, methods=["GET"]))
    case = operation("GET", "/api/v1/health").Case()
    with pytest.raises(PinnedDefectError) as error:
        check_case(case, client, pin=[(cls, lambda *_: True) for cls in classes])
    assert {cls for cls, _message in ast.literal_eval(str(error.value))} == classes


def test_pins_reject_unrecognized_failure(client):
    case = operation("GET", "/api/v1/health").Case()
    with pytest.MonkeyPatch.context() as patch:
        original = client.send

        def send(request):
            response = original(request)
            response.headers["content-type"] = "text/plain"
            return response

        patch.setattr(client, "send", send)
        with pytest.raises(AssertionError, match="Unexpected defects") as error:
            check_case(case, client, pin=[("undeclared-status", lambda *_: True)])
        assert not isinstance(error.value, PinnedDefectError)


@pytest.mark.parametrize("media_type", ["multipart/form-data", "application/x-www-form-urlencoded"])
def test_form_validity_uses_serialized_fields(media_type, client):
    document = {
        "openapi": "3.1.0",
        "info": {"title": "Forms", "version": "1"},
        "paths": {
            "/form": {
                "post": {
                    "operationId": "checkForm",
                    "requestBody": {
                        "required": True,
                        "content": {
                            media_type: {
                                "schema": {
                                    "type": "object",
                                    "required": ["value"],
                                    "properties": {
                                        "value": {"type": "string", "enum": ["60"]},
                                        "optional": {"type": "number", "minimum": 1, "maximum": 3},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    import schemathesis

    op = next(
        result.ok() for result in schemathesis.openapi.from_dict(document).get_all_operations()
    )
    case = op.Case(body={"value": 60}, media_type=media_type)
    with httpx.Client() as transport:
        kwargs = case.as_transport_kwargs(base_url="http://testserver")
        if media_type == "multipart/form-data":
            kwargs["files"] = [
                (name, (filename, str(value), *details))
                for name, (filename, value, *details) in kwargs["files"]
            ]
        request = transport.build_request(**kwargs)
        request.read()
    response = httpx.Response(200, json={}, request=request)
    response.elapsed = timedelta(0)
    assert body_is_invalid(case)
    assert not body_is_invalid(case, response)
    case.body = {}
    request = httpx.Request(
        "POST",
        "http://testserver/form",
        headers={
            "content-type": media_type,
        },
        content=b"",
    )
    response = httpx.Response(200, request=request)
    response.elapsed = timedelta(0)
    assert body_is_invalid(case, response)

    from fastapi.routing import APIRoute

    async def endpoint():
        return JSONResponse({})

    client.app.router.routes.insert(0, APIRoute("/form", endpoint, methods=["POST"]))
    # Serialization turns the numeric input into the valid declared string.
    check_case(op.Case(body={"value": 60}, media_type=media_type), client)
    response = check_case(
        op.Case(body={"value": 60, "optional": ""}, media_type=media_type), client
    )
    assert b"optional" in response.request.content
    for body in (
        NOT_SET,
        None,
        {},
        {"value": 61},
        {"value": ""},
        {"value": 60, "optional": 0},
        {"value": 60, "optional": 4},
    ):
        with pytest.raises(PinnedDefectError, match="accepts-invalid"):
            check_case(
                op.Case(body=body, media_type=media_type),
                client,
                pin=[("accepts-invalid", lambda *_: True)],
            )


@pytest.mark.parametrize("body", [NOT_SET, None, {}], ids=["omitted", "null", "empty-object"])
def test_optional_form_uses_empty_wire_object(client, body):
    from contextlib import ExitStack

    from tests.helpers.web_api import _enter_analysis_patches, _FakeAnalysisResult, _seed_job

    session_id = "optional-form-session"
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        _seed_job(session_id, status="done", result=_FakeAnalysisResult().to_dict())
        case = operation("POST", "/api/v1/sessions/{session_id}/jobs").Case(
            path_parameters={"session_id": session_id},
            body=body,
            media_type="application/x-www-form-urlencoded",
        )
        response = check_case(case, client)
    assert response.status_code == 200
    assert not response.request.content
    assert response.json()["job_id"] != session_id


def test_audio_file_name_reaches_upload_handler(client):
    from contextlib import ExitStack

    from tests.helpers.web_api import _enter_analysis_patches
    from vocal_analyzer.web import analysis_runtime

    case = operation("POST", "/api/v1/jobs").Case(
        body={"file": b"RIFF....WAVE"},
        media_type="multipart/form-data",
    )
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = check_case(case, client, file_names={"file": "voice.wav"})
    assert response.status_code == 200
    job = analysis_runtime._get_job_store().get(response.json()["job_id"])
    assert job.filename == "voice.wav"


@pytest.mark.parametrize(
    "mode,override,expected", [("regression", None, 5), ("regression", 1, 1), ("sweep", 1, 200)]
)
def test_profile_example_budget(monkeypatch, mode, override, expected):
    from hypothesis import given, settings
    from hypothesis import strategies as st

    from . import _harness as harness

    monkeypatch.setattr(harness, "PROFILE", mode)
    monkeypatch.setattr(
        harness, "settings", settings(harness.settings, max_examples=200 if mode == "sweep" else 5)
    )
    samples = []

    @given(st.integers())
    def probe(value):
        samples.append(value)

    if override is None:
        harness.profile(probe)()
    else:
        harness.profile(regression_examples=override)(probe)()
    assert len(samples) == expected
