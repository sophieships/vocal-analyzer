"""Auth and health requests against the committed OpenAPI contract."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ._harness import cases, check_case, operations, profile

OWNS = [
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/docs-links"),
    ("GET", "/api/v1/evidence-status"),
    ("GET", "/api/v1/auth"),
    ("POST", "/api/v1/auth/check"),
]


@pytest.mark.parametrize(
    "operation",
    [
        op
        for op in operations()
        if (op.method.upper(), op.path)
        in {
            ("GET", "/api/v1/health"),
            ("GET", "/api/v1/evidence-status"),
            ("POST", "/api/v1/auth/check"),
        }
    ],
    ids=lambda op: f"{op.method.upper()} {op.path}",
)
@profile
@given(data=st.data())
def test_inside_schema(client, operation, data):
    check_case(data.draw(cases(operation)), client)


@pytest.mark.parametrize(
    "operation", [op for op in operations() if (op.method.upper(), op.path) in OWNS]
)
def test_outside_schema(operation):
    assert not (operation.body or operation.query or operation.headers or operation.cookies)
    assert not operation.path_parameters
    pytest.skip("No request body, constrained parameters, or path identifiers in the golden schema")
