"""Benchmark read operations against the committed OpenAPI contract."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from schemathesis.generation import GenerationMode

from tests.helpers import benchmark_api as benchmark_fixtures
from tests.helpers.benchmark_api import RUN_ID

from ._harness import PinnedDefectError, cases, check_case, operations, profile

benchmark_tree = benchmark_fixtures.benchmark_tree

PREFIX = "/api/v1/benchmarks"
PERF_ID = "20260402T022159Z-64b1b25"
MISSING_ID = "20260101T000000Z-0000000"
OWNS = [
    ("GET", "/api/v1/benchmarks/compare"),
    ("GET", "/api/v1/benchmarks/history"),
    ("GET", "/api/v1/benchmarks/perf/history"),
    ("GET", "/api/v1/benchmarks/perf/runs/{run_id}"),
    ("GET", "/api/v1/benchmarks/runs/{run_id}"),
    ("GET", "/api/v1/benchmarks/runs/{run_id}/results"),
    ("GET", "/api/v1/benchmarks/tolerances"),
]
OPS = [op for op in operations() if (op.method.upper(), op.path) in OWNS]
PATH_OPS = [op for op in OPS if op.path_parameters]
QUERY_OPS = [op for op in OPS if op.query and not op.path.endswith("/results")]


@pytest.fixture(autouse=True)
def seeded_benchmarks(benchmark_tree):
    return benchmark_tree


def identifiers(operation):
    real = PERF_ID if "/perf/" in operation.path else RUN_ID
    return {"run_id": (real, MISSING_ID)}


def missing_run(case, response):
    return (
        response.status_code == 404
        and response.json().get("code") == "run_not_found"
        and (
            (case.path_parameters or {}).get("run_id") == MISSING_ID
            or (case.query or {}).get("run_ids") == MISSING_ID
        )
    )


MISSING = [("undeclared-status", missing_run)]


@pytest.mark.parametrize("operation", OPS, ids=lambda op: op.path)
@profile
@given(data=st.data())
def test_inside_schema(client, operation, data):
    check_case(data.draw(cases(operation, identifiers(operation))), client)


@pytest.mark.parametrize("operation", QUERY_OPS, ids=lambda op: op.path)
@profile
@given(data=st.data())
def test_outside_schema_queries(client, operation, data):
    case = data.draw(
        cases(operation, identifiers(operation), generation_mode=GenerationMode.NEGATIVE)
    )
    check_case(case, client)


@pytest.mark.parametrize(
    "suffix,name",
    [
        ("/history", "suite"),
        ("/runs/{run_id}/results", "entry_id"),
        ("/compare", "entry_id"),
        ("/compare", "run_ids"),
    ],
)
@pytest.mark.parametrize("value", ["invalid\x00identifier", "a" * 1024, "..\\bad"])
def test_query_string_boundaries(client, suffix, name, value):
    operation = next(op for op in OPS if op.path == PREFIX + suffix)
    case = (
        compare_case(RUN_ID)
        if suffix == "/compare"
        else operation.Case(path_parameters={"run_id": RUN_ID} if operation.path_parameters else {})
    )
    case.query = {**(case.query or {}), name: value}
    check_case(case, client)


@pytest.mark.parametrize("operation", PATH_OPS, ids=lambda op: op.path)
@pytest.mark.parametrize("value", ["invalid-id", "invalid%00identifier", "a" * 1024, "..\\bad"])
def test_identifier_boundaries(client, operation, value):
    # The schema permits any string; the handler validates the filename format.
    check_case(operation.Case(path_parameters={"run_id": value}), client)


@pytest.mark.parametrize("operation", PATH_OPS, ids=lambda op: op.path)
@profile
@given(data=st.data())
def test_missing_identifier(client, operation, data):
    check_case(
        data.draw(cases(operation, identifiers(operation), missing=True)), client, known=MISSING
    )


@pytest.mark.parametrize("operation", PATH_OPS, ids=lambda op: op.path)
@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: missing run returns 404; #1200",
)
def test_pin_missing_run(client, operation):
    check_case(operation.Case(path_parameters={"run_id": MISSING_ID}), client, pin=MISSING)


def compare_case(run_id):
    operation = next(op for op in OPS if op.path.endswith("/compare"))
    return operation.Case(query={"metric": "pitch.median", "run_ids": run_id})


@profile
@given(
    metric=st.sampled_from(["pitch.median", "pitch.mean", "formants.f1_median"]),
    entry=st.one_of(st.none(), st.text()),
)
def test_seeded_comparison(client, metric, entry):
    case = compare_case(RUN_ID)
    case.query["metric"] = metric
    if entry is not None:
        case.query["entry_id"] = entry
    check_case(case, client)


@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance undeclared-status: missing compared run is 404; #1200",
)
def test_pin_missing_compared_run(client):
    check_case(compare_case(MISSING_ID), client, pin=MISSING)


def corrupt_run(case, response):
    return response.status_code == 500 and response.json().get("code") == "benchmark_run_corrupt"


CORRUPT = [("server-error", corrupt_run), ("undeclared-status", corrupt_run)]
CORRUPT_ARTIFACTS = [
    ("/runs/{run_id}", "metadata.json"),
    ("/runs/{run_id}/results", "results.json"),
    ("/compare", "metadata.json"),
    ("/compare", "results.json"),
    ("/perf/runs/{run_id}", "results.json"),
]


@pytest.mark.parametrize(("suffix", "artifact"), CORRUPT_ARTIFACTS)
@pytest.mark.xfail(
    strict=True,
    raises=PinnedDefectError,
    reason="contract-conformance server-error: corrupt run JSON deliberately returns 500; #1203",
)
def test_pin_corrupt_artifact(client, benchmark_tree, suffix, artifact):
    operation = next(op for op in OPS if op.path == PREFIX + suffix)
    run_id = PERF_ID if "/perf/" in suffix else RUN_ID
    directory = benchmark_tree / "perf" / "runs" if "/perf/" in suffix else benchmark_tree / "runs"
    (directory / run_id / artifact).write_text("{bad json")
    case = (
        compare_case(run_id)
        if suffix == "/compare"
        else operation.Case(path_parameters={"run_id": run_id})
    )
    check_case(case, client, pin=CORRUPT)
