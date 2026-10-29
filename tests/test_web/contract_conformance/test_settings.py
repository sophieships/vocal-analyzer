"""Golden-contract requests for scalar and structured settings."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ._harness import PinnedDefectError, body_is_invalid, cases, check_case, operations, profile

OWNS = [
    ("GET", "/api/v1/config"),
    ("PUT", "/api/v1/config"),
    ("GET", "/api/v1/preferences"),
    ("PATCH", "/api/v1/preferences"),
    ("GET", "/api/v1/profiles"),
    ("GET", "/api/v1/targets"),
    ("GET", "/api/v1/exercises"),
    ("GET", "/api/v1/ui/catalog"),
]
OPS = [op for op in operations() if (op.method.upper(), op.path) in OWNS]
BODY_OPS = [op for op in OPS if op.body]


def preferences_conflict(case, response):
    return (
        case.operation.path == "/api/v1/preferences"
        and case.operation.method == "patch"
        and response.status_code == 409
        and response.json().get("code") == "preferences_conflict"
    )


def malformed_json(case, response):
    return (
        case.operation.method in {"put", "patch"}
        and case.operation.path in {"/api/v1/config", "/api/v1/preferences"}
        and isinstance(case.body, bytes)
        and body_is_invalid(case)
        and response.status_code == 400
        and response.json().get("code") == "http_error"
        and response.json().get("message") == "There was an error parsing the body"
    )


def scalar_coercion(case, response):
    return response.status_code == 200 and (
        (
            case.operation.method == "put"
            and case.body
            in [
                {"pitch_floor": "75"},
                {"show_classification": "false"},
            ]
        )
        or (
            case.operation.method == "patch"
            and case.body
            == {
                "target_overrides": {"pitch": {"anchor": "180"}},
            }
        )
    )


KNOWN = [
    ("undeclared-status", preferences_conflict),
    ("undeclared-status", malformed_json),
    ("accepts-invalid", scalar_coercion),
]


@pytest.mark.parametrize("operation", OPS, ids=lambda op: f"{op.method.upper()} {op.path}")
@profile
@given(data=st.data())
def test_inside_schema(client, operation, data):
    check_case(data.draw(cases(operation)), client, known=KNOWN)


@pytest.mark.parametrize("operation", BODY_OPS, ids=lambda op: f"{op.method.upper()} {op.path}")
@profile
@given(data=st.data())
def test_outside_body_schema(client, operation, data):
    check_case(data.draw(cases(operation, invalid_body=True)), client, known=KNOWN)


@pytest.mark.parametrize("with_etag", [False, True])
def test_preferences_conditional_write(client, with_etag):
    operation = next(op for op in OPS if op.method == "patch")
    initial = check_case(
        next(op for op in OPS if op.path == operation.path and op.method == "get").Case(), client
    )
    headers = {"If-Match": initial.headers["ETag"]} if with_etag else {}
    response = check_case(
        operation.Case(
            body={"display": {"resonance_unit": "vtl_cm"}},
            media_type="application/json",
            headers=headers,
        ),
        client,
    )
    assert response.json()["display"]["resonance_unit"] == "vtl_cm"


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: stale preferences return 409; #1200",
)
def test_pin_preferences_conflict(client):
    operation = next(op for op in OPS if op.method == "patch")
    initial = check_case(
        next(op for op in OPS if op.path == operation.path and op.method == "get").Case(), client
    )
    check_case(
        operation.Case(
            body={"display": {"resonance_unit": "vtl_cm"}},
            media_type="application/json",
            headers={"If-Match": initial.headers["ETag"]},
        ),
        client,
    )
    case = operation.Case(
        body={}, media_type="application/json", headers={"If-Match": initial.headers["ETag"]}
    )
    check_case(case, client, pin=[("undeclared-status", preferences_conflict)])


# No settings operation has a path identifier. The six GET operations declare no
# query/header/cookie input, so they have no schema-invalid input domain.
# If-Match is an unconstrained string; every serializable header value satisfies
# its wire schema. Conditional writes exercise matching, absent and stale values.


@pytest.mark.parametrize(
    "body",
    [
        {"pitch_floor": 40, "pitch_ceiling": 1200},
        {"pitch_floor": 600, "pitch_ceiling": 1200},
        {"pitch_floor": 40, "pitch_ceiling": 100},
        {"pitch_floor": 39.99},
        {"pitch_floor": 600.01},
        {"pitch_ceiling": 99.99},
        {"pitch_ceiling": 1200.01},
        {"formant_mode": "unknown"},
        {"sibilant_method": "unknown"},
        {"whisper_model": "x" * 4096},
        {"goal_profile": "invalid\x00profile"},
        {"whisper_backend": "../invalid"},
    ],
)
def test_config_boundaries(client, body):
    operation = next(op for op in OPS if op.method == "put")
    check_case(operation.Case(body=body, media_type="application/json"), client)


@pytest.mark.parametrize(
    "body",
    [
        {"layout": {"studio": [{}]}},
        {"layout": {"studio": [{"id": "", "type": "transcript"}]}},
        {"layout": {"studio": [{"id": "x\x00y", "type": "transcript"}]}},
        {"layout": {"studio": [{"id": "x" * 4096, "type": "transcript"}]}},
        {"target_overrides": {"pitch": {"anchor": 60}}},
        {"target_overrides": {"pitch": {"anchor": 700}}},
        {"target_overrides": {"pitch": {"anchor": 59.99}}},
        {"target_overrides": {"pitch": {"anchor": 700.01}}},
        {"surface_display": {"practice": {"chant_level": 0}}},
        {"surface_display": {"practice": {"chant_level": 1}}},
        {"surface_display": {"practice": {"chant_level": 5}}},
        {"display": {"resonance_unit": "unknown"}},
    ],
)
def test_preferences_boundaries(client, body):
    operation = next(op for op in OPS if op.method == "patch")
    check_case(operation.Case(body=body, media_type="application/json"), client)


@pytest.mark.parametrize("operation", BODY_OPS, ids=lambda op: op.method)
@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: malformed JSON returns 400; #1200",
)
def test_pin_malformed_json(client, operation):
    check_case(
        operation.Case(body=b"\x00" * 5, media_type="application/json"),
        client,
        pin=[("undeclared-status", malformed_json)],
    )


@pytest.mark.parametrize(
    "method,body",
    [
        ("put", {"pitch_floor": "75"}),
        ("put", {"show_classification": "false"}),
        ("patch", {"target_overrides": {"pitch": {"anchor": "180"}}}),
    ],
)
@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance accepts-invalid: DTO scalar coercion; #1208",
)
def test_pin_scalar_coercion(client, method, body):
    operation = next(op for op in OPS if op.method == method)
    check_case(
        operation.Case(body=body, media_type="application/json"),
        client,
        pin=[("accepts-invalid", scalar_coercion)],
    )
