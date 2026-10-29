"""Generate golden-contract cases and record only the six conformance defect classes."""

import base64
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import parse_qsl
from uuid import uuid4

import pytest
import schemathesis
from hypothesis import HealthCheck, assume, seed
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from schemathesis import checks
from schemathesis.core import NOT_SET
from schemathesis.core.failures import FailureGroup
from schemathesis.core.transport import Response
from schemathesis.generation import GenerationMode
from schemathesis.generation.meta import ParameterLocation
from schemathesis.specs.openapi import checks as openapi_checks

ROOT = Path(__file__).resolve().parents[3]
GOLDEN = ROOT / "docs/api/openapi.json"
DOCUMENT = json.loads(GOLDEN.read_text())
schema = schemathesis.openapi.from_path(GOLDEN)
PROFILE = os.environ.get("CONTRACT_PROFILE", "regression")
assert PROFILE in {"regression", "sweep"}, f"Unknown CONTRACT_PROFILE: {PROFILE}"
SEED = int(os.environ.get("CONTRACT_SEED", str(int.from_bytes(os.urandom(8), "big"))))
settings = hypothesis_settings(
    deadline=None,
    max_examples=5 if PROFILE == "regression" else int(os.environ.get("CONTRACT_EXAMPLES", "200")),
    derandomize=PROFILE == "regression",
    suppress_health_check=[
        HealthCheck.too_slow,
        HealthCheck.data_too_large,
        HealthCheck.function_scoped_fixture,
    ],
)


def profile(test=None, *, regression_examples=None):
    def apply(test):
        selected = settings
        if PROFILE == "regression" and regression_examples is not None:
            selected = hypothesis_settings(settings, max_examples=regression_examples)
        test = selected(test)
        return seed(SEED)(test) if PROFILE == "sweep" else test

    return apply(test) if test is not None else apply


EXECUTED = Counter()
REPRO_COUNTS = Counter()
RUN_ID = os.environ.setdefault("CONTRACT_RUN_ID", datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f"))
CHECKS = (
    ("server-error", checks.not_a_server_error),
    ("undeclared-status", openapi_checks.status_code_conformance),
    ("content-type", openapi_checks.content_type_conformance),
    ("body-schema", openapi_checks.response_schema_conformance),
    ("header-schema", openapi_checks.response_headers_conformance),
)
SECRET = re.compile(r"authorization|cookie|token|password|secret|api[-_]?key", re.I)


def operations(*, tag=None):
    return [
        result.ok()
        for result in schema.get_all_operations()
        if tag is None or tag in result.ok().definition.raw.get("tags", [])
    ]


def operation_key(operation):
    return f"{operation.method.upper()} {operation.path}"


def registered(operation, *, marks=()):
    return pytest.param(operation, id=operation_key(operation), marks=marks)


def identifier_choices(**existing):
    """Pair each seeded path identifier with a valid-shaped absent identifier."""
    supported = {"job_id", "session_id", "run_id", "record_id", "name"}
    assert existing.keys() <= supported, f"Unknown identifiers: {existing.keys() - supported}"
    return {name: (str(value), str(uuid4())) for name, value in existing.items()}


@st.composite
def cases(
    draw,
    operation,
    ids=None,
    *,
    missing=False,
    invalid_body=False,
    generation_mode=GenerationMode.POSITIVE,
    headers=None,
):
    path_parameters = {}
    for parameter in operation.path_parameters:
        if ids and parameter.name in ids:
            path_parameters[parameter.name] = ids[parameter.name][int(missing)]
    if operation.path_parameters:
        unmapped = {
            parameter.name for parameter in operation.path_parameters
        } - path_parameters.keys()
        assert not unmapped, f"Missing real/missing identifier pairs for: {sorted(unmapped)}"
    positive = draw(
        operation.as_strategy(
            generation_mode=generation_mode,
            path_parameters=path_parameters or None,
            headers=headers,
        )
    )
    if not invalid_body:
        return positive
    negative = draw(
        operation.as_strategy(
            generation_mode=GenerationMode.NEGATIVE,
            path_parameters=positive.path_parameters or {},
            query=positive.query or {},
            headers=positive.headers or {},
            cookies=positive.cookies or {},
        ).filter(lambda case: case.meta.is_negative_at(ParameterLocation.BODY))
    )
    assume(body_is_invalid(negative))
    positive.body = negative.body
    positive.media_type = negative.media_type
    return positive


def body_is_invalid(case, response=None):
    if response is not None and case.media_type in {
        "multipart/form-data",
        "application/x-www-form-urlencoded",
    }:
        sent = case.derive()
        sent.body = {}
        parts = (
            _multipart_parts(
                response.request.content,
                response.request.headers.get("content-type", case.media_type),
            )
            if case.media_type == "multipart/form-data"
            else []
        )
        for part in parts:
            if part.get_filename() is not None or "content-type" in part:
                name = part.get_param("name", header="content-disposition")
                sent.body[name] = part.get_payload(decode=True).decode("latin1")
        wire = Response.from_any(response)
        wire.request.body = response.request.content
        body = case.operation.get_body_for_media_type(case.media_type)
        optional = set(body.optimized_schema.get("properties", {})) - set(
            body.optimized_schema.get("required", [])
        )
        parse_fields = openapi_checks._sent_form_fields

        def form_fields(response, media_type):
            fields = parse_fields(response, media_type)
            assert fields is not None
            return {
                name: texts
                for name, texts in fields.items()
                if name not in optional or any(text != "" for text in texts)
            }

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(openapi_checks, "_sent_form_fields", form_fields)
            return not openapi_checks._form_body_is_valid_as_sent(wire, sent, case.media_type)
    if case.body is NOT_SET:
        return any(body.is_required for body in case.operation.body)
    value = case.body
    if isinstance(value, bytes):
        if "json" in (case.media_type or ""):
            try:
                value = json.loads(value)
            except ValueError:
                return True
        else:
            value = value.decode("latin1")
    return any(
        body.media_type == case.media_type and not body.is_valid(value)
        for body in case.operation.body
    )


def _redact(value):
    if isinstance(value, dict):
        return {
            key: "<redacted>" if SECRET.search(str(key)) else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _multipart_parts(content, content_type):
    message = BytesParser(policy=policy.default).parsebytes(
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + content
    )
    return message.iter_parts()


def _body_repro(content, content_type):
    if not content:
        return None
    if "json" in content_type:
        try:
            return json.loads(content)
        except ValueError:
            return {"encoding": "base64", "data": base64.b64encode(content).decode()}
    if "application/x-www-form-urlencoded" in content_type:
        return {
            "encoding": "form-pairs",
            "pairs": [
                [name, "<redacted>" if SECRET.search(name) else value]
                for name, value in parse_qsl(content.decode(), keep_blank_values=True)
            ],
        }
    if "multipart/" in content_type:
        parts = []
        for part in _multipart_parts(content, content_type):
            name = part.get_param("name", header="content-disposition")
            parts.append(
                {
                    "name": name,
                    "filename": part.get_filename(),
                    "content_type": part.get_content_type(),
                    "base64": "<redacted>"
                    if SECRET.search(name or "")
                    else base64.b64encode(part.get_payload(decode=True)).decode(),
                }
            )
        return {"encoding": "multipart-parts", "parts": parts}
    return {"encoding": "base64", "data": base64.b64encode(content).decode()}


def record_failure(op, request, response, cls):
    key = operation_key(op)
    directory = ROOT / ".contract-conformance"
    directory.mkdir(exist_ok=True)
    name = re.sub(r"[^a-zA-Z0-9_-]", "_", op.definition.raw["operationId"])
    try:
        response_body = response.json()
    except ValueError:
        response_body = response.text
    payload = {
        "method": request.method,
        "path": request.url.path,
        "query": [
            [name, "<redacted>" if SECRET.search(name) else value]
            for name, value in request.url.params.multi_items()
        ],
        "headers": {
            key: value for key, value in request.headers.items() if key.lower() != "x-vocal-auth"
        },
        "body": _body_repro(request.content, request.headers.get("content-type", "")),
        "status": response.status_code,
        "response_headers": dict(response.headers),
        "response_body": response_body,
        "class": cls,
    }
    encoded = json.dumps(_redact(payload), indent=2, default=str) + "\n"
    while True:
        REPRO_COUNTS[key] += 1
        output = directory / f"{name}-{REPRO_COUNTS[key]}.json"
        try:
            with output.open("x") as stream:
                stream.write(encoded)
        except FileExistsError:
            continue
        return output


class PinnedDefectError(AssertionError):
    """Only this exception is expected by a dedicated strict defect pin."""


def check_case(case, client, *, known=(), pin=(), prepare=None, file_names=None):
    if prepare is not None:
        prepare(case, client)
    kwargs = case.as_transport_kwargs(base_url="http://testserver")
    if files := kwargs.get("files"):
        # HTTPX cannot encode integer payloads in Schemathesis's Requests-style file tuples.
        kwargs["files"] = [
            (
                name,
                (
                    file_names[name] if file_names and name in file_names else filename,
                    str(value) if isinstance(value, int) else value,
                    *details,
                ),
            )
            for name, (filename, value, *details) in files
        ]
    request = client.build_request(**kwargs)
    # Early ASGI refusals may return without consuming a multipart stream.
    request.read()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(client._transport, "raise_server_exceptions", False)
        response = client.send(request)
    EXECUTED[operation_key(case.operation)] += 1
    directory = ROOT / ".contract-conformance"
    directory.mkdir(exist_ok=True)
    worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
    (directory / f"counts-{RUN_ID}-{worker}.json").write_text(
        json.dumps(
            {
                "run": RUN_ID,
                "worker": worker,
                "requests": dict(EXECUTED),
                "seed": SEED if PROFILE == "sweep" else None,
            },
            indent=2,
        )
        + "\n"
    )
    failures = []
    for cls, check in CHECKS:
        if (
            cls == "server-error"
            and response.status_code > 500
            and response.headers.get("x-contract-api-error")
        ):
            continue
        try:
            case.validate_response(response, checks=[check])
        except FailureGroup as error:
            failures.append((cls, str(error)))
    definition = case.operation.responses.find_by_status_code(response.status_code)
    if definition is not None:
        missing = [name for name, _ in definition.headers.items() if name not in response.headers]
        if missing:
            failures.append(("header-schema", f"Missing declared response headers: {missing}"))
    if (
        case.media_type
        in {"application/json", "multipart/form-data", "application/x-www-form-urlencoded"}
        and 200 <= response.status_code < 300
        and body_is_invalid(case, response)
    ):
        failures.append(("accepts-invalid", "Schema-invalid request body accepted with 2xx"))
    for cls, _ in failures:
        record_failure(case.operation, response.request, response, cls)
    pinned = [
        (cls, message)
        for cls, message in failures
        if any(expected == cls and predicate(case, response) for expected, predicate in pin)
    ]
    unexpected = [(cls, message) for cls, message in failures if (cls, message) not in pinned]
    if pin:
        assert not unexpected, "Unexpected defects: " + repr(unexpected)
        if pinned:
            raise PinnedDefectError(repr(pinned))
        return response
    failures = [
        (cls, message)
        for cls, message in failures
        if not any(expected == cls and predicate(case, response) for expected, predicate in known)
    ]
    assert not failures, "\n".join(f"{cls}: {message}" for cls, message in failures)
    return response
