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
    body_is_invalid,
    cases,
    check_case,
    identifier_choices,
    operations,
    profile,
)

_REAL_PREPARE = pipeline.prepare_analysis_workspace
OWNS = [
    ("DELETE", "/api/v1/sessions/{session_id}"),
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
]
OPS = [op for op in operations() if (op.method.upper(), op.path) in OWNS]
PATH_OPS = [op for op in OPS if op.path_parameters]


def _op(method, path):
    return next(op for op in OPS if op.method.upper() == method and op.path == path)


def _error(status, code):
    def matches(case, response):
        key = (case.operation.method.upper(), case.operation.path)
        affected = {
            "job_not_found": [pair for pair in OWNS if "{job_id}" in pair[1]],
            "session_not_found": [pair for pair in OWNS if "{session_id}" in pair[1]],
            "job_not_held": [("POST", "/api/v1/jobs/{job_id}/analyze")],
            "reference_not_found": [("GET", "/api/v1/sessions/similarity-trajectory")],
            "session_read_failed": [("GET", "/api/v1/sessions")],
            "upload_too_large": [("POST", "/api/v1/jobs")],
        }
        return (
            key in affected[code]
            and response.status_code == status
            and response.headers.get("x-contract-api-error") == code
        )

    return matches


MEDIA_OPERATIONS = [
    ("GET", "/api/v1/jobs/{job_id}/audio"),
    ("GET", "/api/v1/jobs/{job_id}/events"),
    ("GET", "/api/v1/sessions/{session_id}/audio"),
    ("HEAD", "/api/v1/sessions/{session_id}/audio"),
]


def _media(case, response):
    key = (case.operation.method.upper(), case.operation.path)
    expected = "text/event-stream" if key[1].endswith("/events") else "audio/wav"
    return (
        key in MEDIA_OPERATIONS
        and response.status_code == 200
        and response.headers.get("content-type", "").split(";")[0] == expected
    )


def _bad_cursor(case, response):
    if case.operation.path != "/api/v1/sessions":
        return False
    cursor = response.request.url.params.get("cursor")
    if not cursor or not _error(500, "session_read_failed")(case, response):
        return False
    try:
        decode_cursor(cursor)
    except ValueError:
        return True
    return False


def _deleted(case, response):
    return (case.operation.method.upper(), case.operation.path) == (
        "DELETE",
        "/api/v1/sessions/{session_id}",
    ) and response.status_code == 204


def _accepted_submission(case, response):
    return (
        case.operation.method.upper() == "POST"
        and case.operation.path == "/api/v1/jobs/{job_id}/analyze"
        and response.status_code == 202
        and "job_id" in response.json()
    )


FORM_OPERATIONS = [("POST", "/api/v1/jobs"), ("POST", "/api/v1/sessions/{session_id}/jobs")]


def _blank_numeric(case, response):
    if (
        (case.operation.method.upper(), case.operation.path) not in FORM_OPERATIONS
        or response.status_code != 200
        or not isinstance(case.body, dict)
    ):
        return False
    blank = {name for name in ("pitch_floor", "pitch_ceiling") if case.body.get(name) == ""}
    repaired = case.derive()
    repaired.body = {name: value for name, value in case.body.items() if name not in blank}
    return bool(blank) and not body_is_invalid(repaired)


KNOWN = [
    ("accepts-invalid", _blank_numeric),
    ("server-error", _bad_cursor),
    ("undeclared-status", _bad_cursor),
    ("undeclared-status", _error(404, "job_not_found")),
    ("undeclared-status", _error(404, "session_not_found")),
    ("undeclared-status", _error(409, "job_not_held")),
    ("undeclared-status", _error(404, "reference_not_found")),
    ("undeclared-status", _accepted_submission),
    ("undeclared-status", _deleted),
    ("content-type", _media),
]


@pytest.fixture
def world(client):
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        job_id, session_id = uuid4().hex, uuid4().hex
        _seed_job(job_id, status="done", result=_FakeAnalysisResult().to_dict())
        _seed_job(session_id, status="done", result=_FakeAnalysisResult().to_dict())
        yield identifier_choices(job_id=job_id, session_id=session_id)


def _prepare(case, client):
    if case.operation.method.upper() == "DELETE":
        session_id = case.path_parameters["session_id"]
        if analysis_runtime._get_job_store().get(session_id) is not None:
            analysis_runtime._get_job_store().delete(session_id)
        _seed_job(session_id, status="done", result=_FakeAnalysisResult().to_dict())


@pytest.mark.parametrize("operation", OPS, ids=lambda op: f"{op.method} {op.path}")
@profile
@given(data=st.data())
def test_inside_schema(client, world, operation, data):
    case = data.draw(cases(operation, world))
    check_case(case, client, known=KNOWN, prepare=_prepare, file_names={"file": "voice.wav"})


@pytest.mark.parametrize("operation", OPS, ids=lambda op: f"{op.method} {op.path}")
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


@pytest.mark.parametrize("operation", PATH_OPS, ids=lambda op: f"{op.method} {op.path}")
@profile
@given(data=st.data())
def test_missing_identifier(client, world, operation, data):
    check_case(data.draw(cases(operation, world, missing=True)), client, known=KNOWN)


@pytest.mark.parametrize("operation", PATH_OPS, ids=lambda op: f"{op.method} {op.path}")
@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: missing identifier returns 404; #1200",
)
def test_pin_missing_identifier(client, world, operation):
    case = operation.Case(
        path_parameters={
            parameter.name: world[parameter.name][1] for parameter in operation.path_parameters
        },
    )
    if operation.body:
        case.body, case.media_type = {}, "application/x-www-form-urlencoded"
    check_case(
        case,
        client,
        pin=[
            ("undeclared-status", _error(404, "job_not_found")),
            ("undeclared-status", _error(404, "session_not_found")),
        ],
    )


@pytest.mark.parametrize("method,path", MEDIA_OPERATIONS)
@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance content-type: binary and event responses declare JSON; #1207",
)
def test_pin_media_type(client, world, method, path):
    op = _op(method, path)
    case = op.Case(path_parameters={p.name: world[p.name][0] for p in op.path_parameters})
    check_case(case, client, pin=[("content-type", _media)])


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: completed job cannot submit again (409); #1200",
)
def test_pin_completed_submission(client, world):
    case = _op("POST", "/api/v1/jobs/{job_id}/analyze").Case(
        path_parameters={"job_id": world["job_id"][0]},
    )
    check_case(case, client, pin=[("undeclared-status", _error(409, "job_not_held"))])


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: held job submission returns 202; #1200",
)
def test_pin_held_submission(client, world):
    job_id = uuid4().hex
    _seed_job(job_id, status="held")
    case = _op("POST", "/api/v1/jobs/{job_id}/analyze").Case(path_parameters={"job_id": job_id})
    check_case(case, client, pin=[("undeclared-status", _accepted_submission)])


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
    reason="contract-conformance undeclared-status: successful deletion returns 204; #1200",
)
def test_pin_delete_status(client, world):
    case = _op("DELETE", "/api/v1/sessions/{session_id}").Case(
        path_parameters={"session_id": world["session_id"][0]},
    )
    check_case(case, client, pin=[("undeclared-status", _deleted)])


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: absent speaker reference returns 404; #1200",
)
def test_pin_missing_trajectory_reference(client, world):
    case = _op("GET", "/api/v1/sessions/similarity-trajectory").Case(
        query={"reference": "contract-absent-reference"},
    )
    check_case(case, client, pin=[("undeclared-status", _error(404, "reference_not_found"))])


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance server-error: malformed pagination cursor returns500; #1202",
)
def test_pin_invalid_cursor(client, world):
    case = _op("GET", "/api/v1/sessions").Case(query={"cursor": "0"})
    check_case(
        case, client, pin=[("server-error", _bad_cursor), ("undeclared-status", _bad_cursor)]
    )


@pytest.mark.parametrize(
    "filename", ["voice.wav", "invalid\x00name.wav", "bad:name.wav", "x" * 300 + ".wav"]
)
def test_upload_filename_boundaries(client, world, filename):
    case = _op("POST", "/api/v1/jobs").Case(
        body={"file": "RIFF....WAVE"},
        media_type="multipart/form-data",
    )
    check_case(case, client, file_names={"file": filename})


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: oversized upload returns413; #1200",
)
def test_pin_upload_size_limit(client, world, monkeypatch):
    monkeypatch.setattr("vocal_analyzer.web.uploads.UPLOAD_SIZE_LIMIT_BYTES", 4)
    case = _op("POST", "/api/v1/jobs").Case(
        body={"file": "12345"},
        media_type="multipart/form-data",
    )
    check_case(
        case,
        client,
        file_names={"file": "voice.wav"},
        pin=[("undeclared-status", _error(413, "upload_too_large"))],
    )


@pytest.mark.parametrize("method,path", FORM_OPERATIONS)
@pytest.mark.parametrize("field", ["pitch_floor", "pitch_ceiling"])
@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance accepts-invalid: blank numeric form field accepted; #1200",
)
def test_pin_blank_numeric_form(client, world, method, path, field):
    body = {field: ""}
    if path == "/api/v1/jobs":
        body["file"] = "RIFF....WAVE"
    case = _op(method, path).Case(
        path_parameters={"session_id": world["session_id"][0]} if "{" in path else {},
        body=body,
        media_type="application/x-www-form-urlencoded" if "{" in path else "multipart/form-data",
    )
    check_case(
        case, client, file_names={"file": "voice.wav"}, pin=[("accepts-invalid", _blank_numeric)]
    )
