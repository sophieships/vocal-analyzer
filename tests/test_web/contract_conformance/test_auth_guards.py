"""Cross-cutting write guards; operation ownership stays with the domain lanes."""

from contextlib import ExitStack
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from tests.helpers.web_api import _enter_analysis_patches, _seed_job
from tests.test_web.conftest import analysis_client
from tests.test_web.installed_backup_fixture import isolate, seed
from vocal_analyzer.storage.enrollments import load_enrollment
from vocal_analyzer.web.app import create_app

from ._harness import check_case, operations, profile

OWNS = []
WRITES = [op for op in operations() if op.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}]
SECRET = "contract-test-access-key"
MODES = [(401, "auth_required"), (403, "auth_invalid"), (403, "cross_site_request")]


@pytest.fixture
def guarded(analysis_store, monkeypatch):
    monkeypatch.setenv("VOCAL_WEB_SECRET", SECRET)
    with TestClient(create_app(job_store=analysis_store)) as secured:
        yield secured


def guarded_case(operation, headers):
    return operation.Case(
        path_parameters={
            parameter.name: "contract-missing" for parameter in operation.path_parameters
        },
        headers=headers,
    )


@pytest.mark.parametrize("operation", WRITES, ids=lambda op: f"{op.method.upper()} {op.path}")
@pytest.mark.parametrize(("status", "code"), MODES)
@profile(regression_examples=1)
@given(
    extra=st.dictionaries(
        st.sampled_from(["X-Contract-Probe"]), st.text(alphabet="abc", max_size=8)
    )
)
def test_write_guards(guarded, operation, status, code, extra):
    headers = dict(extra)
    if code == "auth_invalid":
        headers["X-Vocal-Auth"] = "wrong-access-key"
    elif code == "cross_site_request":
        headers.update({"X-Vocal-Auth": SECRET, "Origin": "https://other.example"})
    response = check_case(guarded_case(operation, headers), guarded)
    assert response.status_code == status
    assert response.json()["code"] == code


@pytest.fixture
def guarded_installation(monkeypatch, tmp_path):
    monkeypatch.setenv("VOCAL_WEB_SECRET", SECRET)
    installed = isolate(monkeypatch, tmp_path / "installed")
    seed(installed)
    with analysis_client(installed.store) as client:
        yield client


@pytest.mark.parametrize("operation", WRITES, ids=lambda op: f"{op.method.upper()} {op.path}")
def test_correct_access_key(guarded_installation, operation, monkeypatch):
    guarded = guarded_installation
    enrollment = load_enrollment("me")
    monkeypatch.setattr(
        "vocal_analyzer.web.references_api.enroll_from_audio", lambda *args, **kwargs: enrollment
    )
    path = operation.path
    kwargs = {"headers": {"X-Vocal-Auth": SECRET}}
    if "{session_id}" in path:
        kwargs["path_parameters"] = {"session_id": "session1"}
    elif "{record_id}" in path:
        kwargs["path_parameters"] = {"record_id": "rec-1"}
    elif "{name}" in path:
        kwargs["path_parameters"] = {"name": "me"}
    elif "{job_id}" in path:
        job_id = uuid4().hex
        _seed_job(job_id, status="held")
        kwargs["path_parameters"] = {"job_id": job_id}
    if path == "/api/v1/sessions/{session_id}/transcript":
        kwargs.update(body={"words": [{"text": "hello"}]}, media_type="application/json")
    elif path in {"/api/v1/config", "/api/v1/preferences"}:
        kwargs.update(body={}, media_type="application/json")
    elif path == "/api/v1/browser-errors":
        kwargs.update(
            body={"code": "error", "message": "", "route": "#practice"},
            media_type="application/json",
        )
    elif path == "/api/v1/practice-records":
        kwargs.update(
            body={"record_id": str(uuid4()), "duration_seconds": 1}, media_type="application/json"
        )
    elif path == "/api/v1/jobs":
        kwargs.update(
            body={"file": b"RIFF....WAVE", "mode": "hold"}, media_type="multipart/form-data"
        )
    elif path == "/api/v1/references":
        kwargs.update(
            body={"file": b"RIFF....WAVE", "name": "new-reference"},
            media_type="multipart/form-data",
        )
    elif path in {"/api/v1/backup/restore", "/api/v1/backup/restore/undo"}:
        archive = guarded.get("/api/v1/backup").content
        if path.endswith("/undo"):
            result = guarded.post(
                "/api/v1/backup/restore",
                headers=kwargs["headers"],
                files={"file": ("backup.vab", archive, "application/vnd.vocal-analyzer.backup")},
            )
            assert result.status_code == 200
        else:
            kwargs.update(body={"file": archive}, media_type="multipart/form-data")
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = check_case(
            operation.Case(**kwargs),
            guarded,
            file_names={"file": "voice.wav"}
            if path in {"/api/v1/jobs", "/api/v1/references"}
            else None,
        )
    assert 200 <= response.status_code < 300


def test_health_reports_the_access_key_enabled(guarded):
    operation = next(
        op for op in operations() if op.path == "/api/v1/health" and op.method.upper() == "GET"
    )
    response = check_case(operation.Case(), guarded)
    assert response.json()["shared_secret_enabled"] is True
