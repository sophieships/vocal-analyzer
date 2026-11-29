"""Browser error reports against the committed OpenAPI contract."""

import pytest

from ._harness import check_case, operations

OWNS = [("POST", "/api/v1/browser-errors")]


@pytest.mark.parametrize(("extra_fields", "expected"), [({}, 204), ({"details": {}}, 422)])
def test_browser_error_report_contract(client, extra_fields, expected):
    operation = next(op for op in operations() if (op.method.upper(), op.path) in OWNS)
    case = operation.Case(
        body={"code": "error", "message": "", "route": "#practice", **extra_fields},
        media_type="application/json",
    )

    assert check_case(case, client).status_code == expected
