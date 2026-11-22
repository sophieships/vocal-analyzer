"""Golden-contract coverage for uploads, jobs and saved sessions."""

from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st
from schemathesis.generation import GenerationMode

from tests.helpers.web_api import (
    _enter_analysis_patches,
    _FakeAnalysisResult,
    _seed_job,
    _upload,
)
from tests.test_web.conftest import client as inherited_client
from vocal_analyzer import pipeline
from vocal_analyzer.engine.transcription import WhisperNotAvailableError
from vocal_analyzer.storage.job_cursor import decode_cursor
from vocal_analyzer.web import analysis_runtime

from ._harness import (
    PinnedDefectError,
    cases,
    check_case,
    identifier_choices,
    operations,
    profile,
)

_REAL_PREPARE = pipeline.prepare_analysis_workspace
OWNS = [
    ("DELETE", "/api/v1/sessions/{session_id}"),
    ("GET", "/api/v1/jobs"),
    ("GET", "/api/v1/jobs/{job_id}"),
    ("GET", "/api/v1/jobs/{job_id}/audio"),
    ("GET", "/api/v1/jobs/{job_id}/events"),
    ("GET", "/api/v1/sessions"),
    ("GET", "/api/v1/sessions/similarity-trajectory"),
    ("GET", "/api/v1/sessions/{session_id}"),
    ("GET", "/api/v1/sessions/{session_id}/audio"),
    ("HEAD", "/api/v1/sessions/{session_id}/audio"),
    ("POST", "/api/v1/jobs"),
    ("POST", "/api/v1/jobs/{job_id}/analyze"),
    ("POST", "/api/v1/sessions/{session_id}/jobs"),
    ("PUT", "/api/v1/sessions/{session_id}/transcript"),
]
OPS = [op for op in operations() if (op.method.upper(), op.path) in OWNS]


def _op(method, path):
    return next(op for op in OPS if op.method.upper() == method and op.path == path)


def _bad_cursor(case, response):
    if case.operation.path != "/api/v1/sessions":
        return False
    cursor = response.request.url.params.get("cursor")
    if (
        not cursor
        or response.status_code != 500
        or response.headers.get("x-contract-api-error") != "session_read_failed"
    ):
        return False
    try:
        decode_cursor(cursor)
    except ValueError:
        return True
    return False


KNOWN = [("server-error", _bad_cursor)]


@pytest.fixture
def world(client):
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        job_id, session_id = uuid4().hex, uuid4().hex
        _seed_job(job_id, status="done", result=_FakeAnalysisResult().to_dict())
        _seed_job(session_id, status="done", result=_FakeAnalysisResult().to_dict())
        yield identifier_choices(job_id=job_id, session_id=session_id)


@pytest.mark.parametrize(
    "operation",
    [
        _op(method, path)
        for method, path in [
            ("GET", "/api/v1/jobs/{job_id}"),
            ("GET", "/api/v1/jobs/{job_id}/audio"),
            ("GET", "/api/v1/jobs/{job_id}/events"),
            ("GET", "/api/v1/sessions"),
            ("GET", "/api/v1/sessions/similarity-trajectory"),
            ("GET", "/api/v1/sessions/{session_id}/audio"),
            ("HEAD", "/api/v1/sessions/{session_id}/audio"),
            ("POST", "/api/v1/jobs"),
            ("POST", "/api/v1/jobs/{job_id}/analyze"),
            ("POST", "/api/v1/sessions/{session_id}/jobs"),
            ("PUT", "/api/v1/sessions/{session_id}/transcript"),
        ]
    ],
    ids=lambda op: f"{op.method} {op.path}",
)
@profile
@given(data=st.data())
def test_inside_schema(client, world, operation, data):
    case = data.draw(cases(operation, world))
    check_case(case, client, known=KNOWN, file_names={"file": "voice.wav"})


@pytest.mark.parametrize(
    "operation",
    [
        _op(method, path)
        for method, path in [
            ("GET", "/api/v1/jobs"),
            ("GET", "/api/v1/sessions"),
            ("GET", "/api/v1/sessions/similarity-trajectory"),
            ("POST", "/api/v1/jobs"),
            ("POST", "/api/v1/sessions/{session_id}/jobs"),
            ("PUT", "/api/v1/sessions/{session_id}/transcript"),
        ]
    ],
    ids=lambda op: f"{op.method} {op.path}",
)
@profile
@given(data=st.data())
def test_outside_schema(client, world, operation, data):
    if operation.body:
        case = data.draw(cases(operation, world, invalid_body=True))
    elif operation.path.endswith("similarity-trajectory"):
        # Unconstrained strings have no schema-negative domain; exercise boundary values.
        case = operation.Case(
            query={
                "reference": data.draw(
                    st.sampled_from(["invalid\x00identifier", "bad:name", "x" * 300])
                )
            }
        )
    elif operation.query or operation.headers or operation.cookies:
        # These query strings/integers have a negative domain through their types.
        case = data.draw(cases(operation, world, generation_mode=GenerationMode.NEGATIVE))
    else:
        # Path IDs are unconstrained strings; %00 reaches ASGI as a decoded NUL.
        parameter = next(iter(operation.path_parameters))
        value = data.draw(st.sampled_from(["invalid%00identifier", "bad:name", "x" * 300]))
        case = operation.Case(path_parameters={parameter.name: value})
    check_case(case, client, known=KNOWN, file_names={"file": "voice.wav"})


@pytest.mark.parametrize(
    "operation",
    [
        _op(method, path)
        for method, path in [
            ("DELETE", "/api/v1/sessions/{session_id}"),
            ("GET", "/api/v1/jobs/{job_id}/audio"),
            ("GET", "/api/v1/jobs/{job_id}/events"),
            ("GET", "/api/v1/sessions/{session_id}/audio"),
            ("HEAD", "/api/v1/sessions/{session_id}/audio"),
            ("POST", "/api/v1/jobs/{job_id}/analyze"),
            ("POST", "/api/v1/sessions/{session_id}/jobs"),
            ("PUT", "/api/v1/sessions/{session_id}/transcript"),
        ]
    ],
    ids=lambda op: f"{op.method} {op.path}",
)
@profile
@given(data=st.data())
def test_missing_identifier(client, world, operation, data):
    check_case(data.draw(cases(operation, world, missing=True)), client, known=KNOWN)


def test_terminal_stream_is_bounded(client, world):
    with client.stream("GET", f"/api/v1/jobs/{world['job_id'][0]}/events", timeout=2) as response:
        lines = iter(response.iter_lines())
        assert next(lines) == "event: snapshot"
        assert any(line == "event: done" for _, line in zip(range(8), lines, strict=False))


@pytest.fixture(scope="module")
def real_session(tmp_path_factory):
    """Run one acoustic analysis synchronously; optional neural models stay unavailable."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("vocal_analyzer.web.app.check_frontend_bundle", lambda *_args: None)
        generator = inherited_client.__wrapped__(tmp_path_factory.mktemp("contract-real"), patch)
        client = next(generator)
        patch.setattr(pipeline, "prepare_analysis_workspace", _REAL_PREPARE)

        def unavailable(*args, **kwargs):
            raise WhisperNotAvailableError("Contract test disables model downloads")

        patch.setattr("vocal_analyzer.engine.transcription.transcribe_audio", unavailable)
        audio = Path(__file__).resolve().parents[3] / "spikes/fixtures/cmu-slt-a0001.wav"
        try:
            response = _upload(client, content=audio.read_bytes(), sibilant_method="energy")
            assert response.status_code == 200, response.text
            session_id = response.json()["job_id"]
            assert analysis_runtime._get_job_store().get(session_id).status == "done"
            yield client, session_id
        finally:
            generator.close()


@pytest.mark.xdist_group(name="contract-real-session")
@pytest.mark.parametrize("path", ["/api/v1/sessions", "/api/v1/sessions/{session_id}"])
def test_real_session_response(real_session, path):
    client, session_id = real_session
    case = _op("GET", path).Case(
        path_parameters={"session_id": session_id} if "{" in path else {},
    )
    check_case(case, client)


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance server-error: malformed pagination cursor returns500; #1202",
)
def test_pin_invalid_cursor(client, world):
    case = _op("GET", "/api/v1/sessions").Case(query={"cursor": "0"})
    check_case(case, client, pin=[("server-error", _bad_cursor)])


@pytest.mark.parametrize("filename", ["x" * 300 + ".wav"])
def test_upload_filename_boundaries(client, world, filename):
    case = _op("POST", "/api/v1/jobs").Case(
        body={"file": "RIFF....WAVE"},
        media_type="multipart/form-data",
    )
    check_case(case, client, file_names={"file": filename})
