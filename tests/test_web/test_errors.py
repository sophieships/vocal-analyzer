"""Tests for the structured error envelope (web/errors.py)."""

from __future__ import annotations

import json
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

from vocal_analyzer.storage.jobs import Job, JobStore
from vocal_analyzer.web import analysis_runtime as api_module
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.errors import (
    CODE_JOB_NOT_FOUND,
    CODE_NO_FILE_PROVIDED,
    CODE_RUN_NOT_FOUND,
    CODE_SESSION_NOT_FOUND,
    CODE_UNKNOWN_METRIC,
    CODE_UPLOAD_TOO_LARGE,
    CODE_VALIDATION_FAILED,
    ApiError,
    RaisedApiError,
    api_error_response,
)


def _client() -> TestClient:
    return TestClient(create_app())


# Module-level so ``from __future__ import annotations`` doesn't stringify
# the type — FastAPI relies on ``get_type_hints`` to recognize this as a
# request-body parameter, and that needs the class in module scope.
class _CustomValidatorBody(BaseModel):
    x: int

    @field_validator("x")
    @classmethod
    def _check(cls, v: int) -> int:
        if v < 10:
            raise ValueError("too small")
        return v


# ── ApiError unit tests ─────────────────────────────────────────────


def test_api_error_payload_has_code_message_and_legacy_alias():
    err = ApiError(code="x", message="m", status=400)
    payload = err.to_payload()
    assert payload["code"] == "x"
    assert payload["message"] == "m"
    assert payload["error"] == "m"  # legacy alias
    assert "details" not in payload


def test_api_error_includes_details_when_provided():
    err = ApiError(code="x", message="m", status=400, details={"k": 1})
    payload = err.to_payload()
    assert payload["details"] == {"k": 1}


def test_api_error_response_uses_supplied_status():
    resp = api_error_response(ApiError(code="x", message="m", status=418))
    assert resp.status_code == 418
    body = json.loads(resp.body)
    assert body["code"] == "x"


# ── RaisedApiError raise path ─────────────────────────────────────────


def test_raised_api_error_carries_error_and_message():
    err = ApiError(code="x", message="m", status=400)
    exc = RaisedApiError(err)
    assert exc.error is err
    assert str(exc) == "m"


def test_raised_api_error_renders_structured_envelope():
    app = create_app()

    @app.get("/boom")
    async def boom() -> None:
        raise RaisedApiError(ApiError(code="x", message="m", status=418, details={"k": 1}))

    # The route was appended after the root StaticFiles mount, which would
    # otherwise swallow the request; move it ahead of the mount.
    app.router.routes.insert(0, app.router.routes.pop())

    client = TestClient(app)
    resp = client.get("/boom")
    assert resp.status_code == 418
    body = resp.json()
    assert body["code"] == "x"
    assert body["message"] == "m"
    assert body["error"] == "m"
    assert body["details"] == {"k": 1}


# ── End-to-end shape across known endpoints ─────────────────────────


def test_status_404_returns_structured_envelope():
    client = _client()
    resp = client.get("/api/v1/jobs/nonexistent")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == CODE_JOB_NOT_FOUND
    assert body["message"] == "Job not found"
    # Legacy alias still present so pre-v1 dashboards keep working
    assert body["error"] == body["message"]


def test_result_404_returns_structured_envelope():
    client = _client()
    resp = client.get("/api/v1/jobs/nonexistent")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == CODE_JOB_NOT_FOUND


def test_session_404_returns_structured_envelope():
    client = _client()
    resp = client.get("/api/v1/sessions/missing")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == CODE_SESSION_NOT_FOUND


def test_upload_missing_file_field_returns_structured_envelope():
    """No multipart `file` field at all → FastAPI 422 in the new shape.

    The hand-written ``no_file_provided`` branch covers a different
    edge (``file.filename`` empty); the FastAPI-driven branch is the
    common case and must follow the same envelope.
    """
    client = _client()
    resp = client.post("/api/v1/jobs")
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == CODE_VALIDATION_FAILED
    assert "file" in body["message"]


def test_upload_no_file_provided_branch():
    """Direct unit test of the hand-written ``no_file_provided`` branch."""
    from unittest.mock import AsyncMock, MagicMock

    from vocal_analyzer.web import jobs_api as api_module
    from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings

    file = MagicMock()
    file.filename = ""
    file.close = AsyncMock()
    import asyncio

    async def call() -> object:
        return await api_module.upload_audio(file=file, settings=AnalysisSettings())

    with pytest.raises(RaisedApiError) as exc_info:
        asyncio.run(call())

    assert exc_info.value.error.code == CODE_NO_FILE_PROVIDED
    assert exc_info.value.error.status == 400


def test_upload_validation_error_returns_structured_envelope():
    client = _client()
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"pitch_floor": "10"},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == CODE_VALIDATION_FAILED
    assert "pitch_floor" in body["message"]


def test_fastapi_query_validation_uses_envelope():
    """Pydantic-driven 422s (e.g. Query(ge=1)) must follow the same shape."""
    client = _client()
    resp = client.get("/api/v1/benchmarks/history?limit=99999")
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == CODE_VALIDATION_FAILED
    assert "limit" in body["message"].lower()
    # Pydantic's full error list is preserved for debugging
    assert "errors" in body["details"]


def test_benchmark_unknown_metric_returns_envelope():
    client = _client()
    resp = client.get(
        "/api/v1/benchmarks/compare?metric=does_not_exist&run_ids=20240101T000000Z-abcdef0",
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == CODE_UNKNOWN_METRIC
    assert body["details"] == {"metric": "does_not_exist"}


def test_benchmark_run_not_found_returns_envelope():
    client = _client()
    resp = client.get("/api/v1/benchmarks/runs/20240101T000000Z-abcdef0")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == CODE_RUN_NOT_FOUND


def test_benchmark_history_unreadable_returns_envelope(monkeypatch):
    """Failure inside ``benchmarks.history.read_history`` surfaces as a
    ``benchmark_history_unreadable`` 500 with the structured envelope.
    """
    import benchmarks.history as bench_history
    from vocal_analyzer.web.errors import CODE_BENCHMARK_HISTORY_UNREADABLE

    def raise_oserror() -> object:
        raise OSError("disk read failed")

    monkeypatch.setattr(bench_history, "read_history", raise_oserror)
    client = _client()
    resp = client.get("/api/v1/benchmarks/history")
    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == CODE_BENCHMARK_HISTORY_UNREADABLE


def test_benchmark_run_corrupt_returns_envelope(tmp_path, monkeypatch):
    """A run dir whose ``metadata.json`` is unparsable surfaces as a
    ``benchmark_run_corrupt`` 500.
    """
    from vocal_analyzer.web import benchmark_api as bench_api
    from vocal_analyzer.web.errors import CODE_BENCHMARK_RUN_CORRUPT

    run_id = "20240101T000000Z-abc1234"
    runs_dir = tmp_path / "runs"
    (runs_dir / run_id).mkdir(parents=True)
    (runs_dir / run_id / "metadata.json").write_text("{not valid json")
    monkeypatch.setattr(bench_api, "RUNS_DIR", runs_dir)

    client = _client()
    resp = client.get(f"/api/v1/benchmarks/runs/{run_id}")
    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == CODE_BENCHMARK_RUN_CORRUPT
    assert body["details"]["artifact"] == "metadata.json"


def test_audio_not_found_for_live_job_returns_envelope(tmp_path):
    """When a live job's audio file disappears under the executor,
    ``GET /api/v1/jobs/{id}/audio`` returns a structured ``audio_not_found``."""
    from vocal_analyzer.web.errors import CODE_AUDIO_NOT_FOUND

    job_id = "audio-gone"
    api_module._job_store = JobStore(tmp_path / "jobstore")
    job = Job.new(
        id=job_id,
        audio_path=str(tmp_path / "missing.wav"),
        filename="x.wav",
    ).with_updates(status="done", phase="done", label="x.wav", result={})
    api_module._get_job_store().create(job)
    try:
        client = _client()
        resp = client.get(f"/api/v1/jobs/{job_id}/audio")
        assert resp.status_code == 404
        body = resp.json()
        assert body["code"] == CODE_AUDIO_NOT_FOUND
    finally:
        api_module._job_store = None


def test_incomplete_job_resource_omits_result(tmp_path):
    """Incomplete job resources expose state without a result payload."""
    job_id = "test1234"
    api_module._job_store = JobStore(tmp_path / "jobstore")
    api_module._get_job_store().create(
        Job.new(
            id=job_id,
            audio_path=str(tmp_path / "x.wav"),
            filename="x.wav",
        )
    )
    try:
        client = _client()
        resp = client.get(f"/api/v1/jobs/{job_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "queued"
        assert "result" not in body
    finally:
        api_module._job_store = None


def test_validation_handler_serializes_when_custom_validator_raises():
    """A route that uses a Pydantic body model with a custom validator
    must not crash the exception handler. Pydantic puts the original
    ``ValueError`` inside ``ctx.error`` of every error entry; that
    object is not JSON-serializable. Confirms scrub_pydantic_errors
    removes it before JSONResponse runs.
    """
    from fastapi import FastAPI
    from fastapi.exceptions import RequestValidationError

    from vocal_analyzer.web.app import _validation_exception_handler

    inner = FastAPI()
    inner.add_exception_handler(
        RequestValidationError,
        _validation_exception_handler,
    )

    @inner.post("/echo")
    async def echo(body: _CustomValidatorBody) -> dict[str, int]:
        return {"x": body.x}

    client = TestClient(inner)
    resp = client.post("/echo", json={"x": 1})
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == CODE_VALIDATION_FAILED
    # Custom-validator wording surfaces, prefix stripped:
    assert "too small" in body["message"]
    # ctx.error scrubbed to a JSON-safe string, not raw ValueError:
    raw_ctx = body["details"]["errors"][0].get("ctx", {})
    assert isinstance(raw_ctx.get("error"), str)


def test_format_validation_error_joins_multiple_errors():
    """Multi-field failures concatenate with '; '."""
    client = _client()
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"pitch_floor": "10", "formant_mode": "diagonal"},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert "pitch_floor" in body["message"]
    assert "formant_mode" in body["message"]
    assert "; " in body["message"]


def test_format_validation_error_uses_wire_field_name_for_model():
    """422 message references the multipart name ('model'), not the
    DTO's internal 'whisper_model'."""
    client = _client()
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"model": "huge"},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert "model:" in body["message"]
    assert "whisper_model" not in body["message"]


def test_upload_too_large_envelope(monkeypatch):
    """The 413 path returns the structured shape.

    Monkeypatches the limit down so the test actually exercises the
    branch instead of hoping a 500 MB upload fits in the test client.
    """
    from vocal_analyzer.web import analysis_runtime

    monkeypatch.setattr(analysis_runtime, "UPLOAD_SIZE_LIMIT_BYTES", 1024)
    client = _client()
    payload = b"\x00" * 4096  # 4 KB > 1 KB limit
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(payload), "audio/wav")},
    )
    assert resp.status_code == 413
    body = resp.json()
    assert body["code"] == CODE_UPLOAD_TOO_LARGE
