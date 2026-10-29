"""The first four operations exercise the complete golden-contract path."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ._harness import cases, check_case, operations, profile

OWNS = [
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/docs-links"),
    ("GET", "/api/v1/evidence-status"),
    ("GET", "/api/v1/ui/catalog"),
]


@pytest.mark.parametrize(
    "operation",
    [op for op in operations() if (op.method.upper(), op.path) in OWNS],
    ids=lambda op: f"{op.method.upper()} {op.path}",
)
@profile
@given(data=st.data())
def test_inside_schema(client, operation, data):
    check_case(data.draw(cases(operation)), client)
