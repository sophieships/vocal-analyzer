"""The coverage plugin and the matrix credit each test with every arc it ran.

Each case runs a toy test package under the plugin and pytest-cov, as ``make test-audit``
does, then the matrix step on its output. Every function in the toy library is one line,
so a test's row is named by the functions whose arcs it holds.
"""

from __future__ import annotations

import csv
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from scripts.test_audit import matrix

pytestmark = pytest.mark.xdist_group(name="test_audit_toy")

REPO = Path(__file__).resolve().parents[2]

_LIBRARY = [
    *("worker_first", "worker_other", "module_b", "module_c", "function_teardown"),
    *("class_teardown", "module_teardown", "package_teardown", "session_teardown"),
    *("dynamic_setup", "body_dynamic_setup", "base_setup", "child_setup"),
    *("knob_on", "knob_off", "punct"),
]

TOY = {
    "pytest.ini": "[pytest]\n",
    "toylib/__init__.py": "",
    "toylib/lib.py": "".join(f"def {name}():\n    return 1\n\n\n" for name in _LIBRARY),
    "tests/__init__.py": "",
    "tests/conftest.py": """\
import os

import pytest

from toylib import lib


@pytest.fixture(scope="module")
def per_worker():
    if os.environ.get("PYTEST_XDIST_WORKER") == "gw0":
        return lib.worker_first()
    return lib.worker_other()


@pytest.fixture(scope="module")
def per_module(request):
    if request.module.__name__.endswith("test_b"):
        return lib.module_b()
    return lib.module_c()


@pytest.fixture
def per_test():
    yield
    lib.function_teardown()


@pytest.fixture(scope="class")
def per_class():
    yield
    lib.class_teardown()


@pytest.fixture(scope="module")
def module_scoped():
    yield
    lib.module_teardown()


@pytest.fixture(scope="package")
def package_scoped():
    yield
    lib.package_teardown()


@pytest.fixture(scope="session")
def session_scoped():
    yield
    lib.session_teardown()


@pytest.fixture(scope="module")
def dynamic():
    return lib.dynamic_setup()


@pytest.fixture(scope="module")
def uses_dynamic(request):
    return request.getfixturevalue("dynamic")


@pytest.fixture(scope="module")
def body_dynamic():
    return lib.body_dynamic_setup()


@pytest.fixture(scope="module")
def base():
    return lib.base_setup()


@pytest.fixture(scope="module")
def knob(request):
    return lib.knob_on() if request.param else lib.knob_off()
""",
    # Collected first, so xdist sends the two groups to different workers.
    "tests/test_a.py": """\
import pytest


@pytest.mark.xdist_group("one")
def test_on_one(per_worker):
    pass


@pytest.mark.xdist_group("two")
def test_on_two(per_worker):
    pass
""",
    "tests/test_b.py": """\
import pytest

from toylib import lib


def test_module_instance_b(per_module):
    pass


def test_teardowns(per_test, module_scoped, package_scoped, session_scoped):
    pass


class TestClass:
    def test_class_teardown(self, per_class):
        pass


def test_dynamic_anchor(dynamic):
    pass


def test_dynamic_user(uses_dynamic):
    pass


def test_dynamic_user_again(uses_dynamic):
    pass


def test_body_dynamic(request):
    request.getfixturevalue("body_dynamic")


@pytest.fixture
def base(base):
    return base + lib.child_setup()


def test_override(base):
    pass


@pytest.mark.parametrize("knob", [True, False], indirect=True)
def test_indirect(knob):
    pass


@pytest.mark.parametrize("value", ["http://[::1]:8642", "two words"])
def test_punct(value):
    lib.punct()
""",
    "tests/test_c.py": """\
import pytest


def test_module_instance_c(per_module):
    pass


def test_fails():
    assert False


def test_skipped():
    pytest.skip("on purpose")


@pytest.mark.xfail(reason="on purpose")
def test_xfails():
    assert False
""",
}

OUTCOMES = {
    "tests/test_a.py::test_on_one": "passed",
    "tests/test_a.py::test_on_two": "passed",
    "tests/test_b.py::TestClass::test_class_teardown": "passed",
    "tests/test_b.py::test_body_dynamic": "passed",
    "tests/test_b.py::test_dynamic_anchor": "passed",
    "tests/test_b.py::test_dynamic_user": "passed",
    "tests/test_b.py::test_dynamic_user_again": "passed",
    "tests/test_b.py::test_indirect[False]": "passed",
    "tests/test_b.py::test_indirect[True]": "passed",
    "tests/test_b.py::test_module_instance_b": "passed",
    "tests/test_b.py::test_override": "passed",
    "tests/test_b.py::test_punct[http://[::1]:8642]": "passed",
    "tests/test_b.py::test_punct[two words]": "passed",
    "tests/test_b.py::test_teardowns": "passed",
    "tests/test_c.py::test_fails": "failed",
    "tests/test_c.py::test_module_instance_c": "passed",
    "tests/test_c.py::test_skipped": "skipped",
    "tests/test_c.py::test_xfails": "skipped",
}


@dataclass
class Audit:
    rows: dict[str, set[str]]  # test -> toy functions whose arcs its row holds, unfiltered
    outcomes: dict[str, str]  # from tests.csv
    arcs: dict[str, int]  # from tests.csv, after dropping failing tests and environment arcs
    written: set[str]  # every test id in the matrix outputs


def _ids(path: Path) -> Iterator[str]:
    return (line for line in path.read_text().splitlines() if not line.startswith("#"))


def _audit(root: Path, *pytest_args: str) -> Audit:
    toy, data, out = root / "toy", root / "coverage", root / "matrix"
    for name, text in TOY.items():
        (toy / name).parent.mkdir(parents=True, exist_ok=True)
        (toy / name).write_text(text)
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("PYTEST_", "COV_", "COVERAGE_", "VOCAL_TEST_AUDIT_"))
    }
    env |= {
        "PYTHONPATH": os.pathsep.join([str(REPO), str(toy)]),
        "VOCAL_TEST_AUDIT_OUT": str(data),
        "COVERAGE_FILE": str(data / ".coverage"),
    }
    run = subprocess.run(
        [
            *(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"),
            *("-p", "scripts.test_audit.contexts", "--cov=toylib", "--cov-branch", "--cov-report="),
            *pytest_args,
        ],
        cwd=toy,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1, run.stdout + run.stderr  # test_fails fails
    matrix.main(
        [
            *("--coverage", str(data / ".coverage"), "--fixtures", str(data)),
            *("--root", str(toy), "--out", str(out)),
        ]
    )
    records = matrix.read_test_records(data)
    built = matrix.build_matrix(
        data / ".coverage", {t: r["fixtures"] for t, r in records.items()}, toy
    )
    rows = {
        test: {
            built.functions[built.arc_function[arc]].qualname
            for arc in built.covered.indices[built.covered.indptr[i] : built.covered.indptr[i + 1]]
        }
        for i, test in enumerate(built.tests)
    }
    table = list(csv.DictReader((out / "tests.csv").open()))
    written = {row["test"] for row in table} | set(np.load(out / "matrix.npz")["tests"].tolist())
    for name in ("candidates.txt", "clusters.txt", "no-coverage.txt"):
        written |= set(_ids(out / name))
    return Audit(
        rows,
        {row["test"]: row["outcome"] for row in table},
        {row["test"]: int(row["arcs"]) for row in table},
        written,
    )


@pytest.fixture(scope="module")
def serial(tmp_path_factory: pytest.TempPathFactory) -> Audit:
    return _audit(tmp_path_factory.mktemp("serial"))


def test_each_node_id_gets_the_outcome_pytest_reported(serial: Audit) -> None:
    assert serial.outcomes == OUTCOMES
    # A passing test whose id holds "::" and spaces keeps its arcs.
    assert serial.arcs["tests/test_b.py::test_punct[http://[::1]:8642]"] == 2
    assert serial.arcs["tests/test_b.py::test_punct[two words]"] == 2


@pytest.fixture(scope="module")
def two_workers(tmp_path_factory: pytest.TempPathFactory) -> Audit:
    return _audit(tmp_path_factory.mktemp("xdist"), "-n", "2", "--dist", "loadgroup")


def test_tests_in_an_xdist_group_are_written_under_their_pytest_node_id(
    two_workers: Audit,
) -> None:
    assert two_workers.written == set(OUTCOMES)
    assert two_workers.outcomes == OUTCOMES


def _rows(audit: Audit, *tests: str) -> dict[str, set[str]]:
    return {f"tests/{test}": audit.rows[f"tests/{test}"] for test in tests}


def test_shared_fixtures_a_test_reaches_at_run_time_are_credited_to_it(serial: Audit) -> None:
    assert _rows(
        serial,
        "test_b.py::test_dynamic_anchor",
        "test_b.py::test_dynamic_user",
        "test_b.py::test_dynamic_user_again",
        "test_b.py::test_body_dynamic",
        "test_b.py::test_override",
        "test_b.py::test_indirect[True]",
        "test_b.py::test_indirect[False]",
    ) == {
        "tests/test_b.py::test_dynamic_anchor": {"dynamic_setup"},
        # uses_dynamic fetches dynamic by name; the second user finds it cached.
        "tests/test_b.py::test_dynamic_user": {"dynamic_setup"},
        "tests/test_b.py::test_dynamic_user_again": {"dynamic_setup"},
        "tests/test_b.py::test_body_dynamic": {"body_dynamic_setup"},
        # The function-scoped override requests the module-scoped fixture it overrides.
        "tests/test_b.py::test_override": {"base_setup", "child_setup"},
        "tests/test_b.py::test_indirect[True]": {"knob_on"},
        "tests/test_b.py::test_indirect[False]": {"knob_off"},
    }


def test_each_test_is_credited_with_the_shared_fixture_instance_it_used(
    serial: Audit, two_workers: Audit
) -> None:
    # One conftest fixture, set up once per module, takes a different branch in each.
    assert _rows(
        serial, "test_b.py::test_module_instance_b", "test_c.py::test_module_instance_c"
    ) == {
        "tests/test_b.py::test_module_instance_b": {"module_b"},
        "tests/test_c.py::test_module_instance_c": {"module_c"},
    }
    # One module fixture, set up on each of two workers, takes a different branch on each.
    on_one, on_two = _rows(two_workers, "test_a.py::test_on_one", "test_a.py::test_on_two").values()
    assert {frozenset(on_one), frozenset(on_two)} == {
        frozenset({"worker_first"}),
        frozenset({"worker_other"}),
    }


@pytest.mark.parametrize("mode", ["serial", "two_workers"])
def test_teardown_is_credited_to_the_tests_that_used_what_it_tears_down(
    mode: str, request: pytest.FixtureRequest
) -> None:
    audit: Audit = request.getfixturevalue(mode)
    assert _rows(
        audit, "test_b.py::test_teardowns", "test_b.py::TestClass::test_class_teardown"
    ) == {
        "tests/test_b.py::test_teardowns": {
            "function_teardown",
            "module_teardown",
            "package_teardown",
            "session_teardown",
        },
        "tests/test_b.py::TestClass::test_class_teardown": {"class_teardown"},
    }
    teardowns = {"module_teardown", "package_teardown", "session_teardown", "class_teardown"}
    others = {t for t, row in audit.rows.items() if row & teardowns} - {
        "tests/test_b.py::test_teardowns",
        "tests/test_b.py::TestClass::test_class_teardown",
    }
    assert others == set()
