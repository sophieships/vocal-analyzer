"""Pytest plugin: record coverage per test, crediting shared fixtures to every user.

Load it with ``-p scripts.test_audit.contexts`` next to ``--cov`` (and without
``--cov-context``). A test's own setup and call run under the context ``<nodeid>|run``,
where ``<nodeid>`` is the pytest node id without the ``@<group>`` suffix xdist adds under
``--dist loadgroup``. A fixture wider than function scope runs once for many tests, so its
setup runs under ``fixture|<id>`` instead, and the plugin writes which of those fixture
contexts each test used to ``<VOCAL_TEST_AUDIT_OUT>/fixtures-<worker>.jsonl``, with the
test's outcome, duration and markers and whether the test or one of its shared fixtures
started a subprocess (seen through the interpreter's audit events). Teardown is not
recorded. :mod:`scripts.test_audit.matrix` joins the two.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import coverage
import pytest

_records: dict[str, dict[str, Any]] = {}  # by item.nodeid, which the reports carry
_stack: list[str] = [""]
_spawned: set[str] = set()
_SPAWN_EVENTS = {"subprocess.Popen", "os.system", "os.posix_spawn", "os.exec", "os.spawn"}


def _audit(event: str, args: tuple[object, ...]) -> None:
    if event in _SPAWN_EVENTS and _stack[-1]:
        _spawned.add(_stack[-1].removesuffix("|run"))


sys.addaudithook(_audit)


def _switch(context: str) -> None:
    cov = coverage.Coverage.current()
    if cov is not None:
        cov.switch_context(context)


def _push(context: str) -> None:
    _stack.append(context)
    _switch(context)


def _pop() -> None:
    _stack.pop()
    _switch(_stack[-1])


def fixture_context(fixturedef: Any, param_index: int | None) -> str:
    """Name the context one instance of a shared fixture runs under."""
    suffix = "" if param_index is None else f"[{param_index}]"
    return f"fixture|{fixturedef.baseid}::{fixturedef.argname}{suffix}"


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef: Any, request: Any) -> Generator[None, None, None]:
    if fixturedef.scope == "function":
        yield
        return
    index = getattr(request, "param_index", None) if hasattr(request, "param") else None
    _push(fixture_context(fixturedef, index))
    try:
        yield
    finally:
        _pop()


def _shared_fixture_contexts(item: pytest.Item) -> list[str]:
    info = getattr(item, "_fixtureinfo", None)
    if info is None:
        return []
    indices = getattr(getattr(item, "callspec", None), "indices", {})
    contexts = []
    for name in item.fixturenames:  # type: ignore[attr-defined]
        defs = info.name2fixturedefs.get(name)
        if not defs or defs[-1].scope == "function":
            continue
        fixturedef = defs[-1]
        index = indices.get(name) if fixturedef.params is not None else None
        contexts.append(fixture_context(fixturedef, index))
    return contexts


def _node_id(item: pytest.Item) -> str:
    """The item's pytest node id; ``--dist loadgroup`` appends ``@<group>`` to ``item.nodeid``."""
    return f"{item.parent.nodeid}::{item.name}" if item.parent else item.nodeid


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item: pytest.Item) -> Generator[None, None, None]:
    test = _node_id(item)
    _records[item.nodeid] = {
        "test": test,
        "fixtures": _shared_fixture_contexts(item),
        "markers": sorted({mark.name for mark in item.iter_markers()}),
        "outcome": "passed",
        "seconds": 0.0,
    }
    _stack[:] = ["", f"{test}|run"]
    _switch(_stack[-1])
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item: pytest.Item) -> Generator[None, None, None]:
    _stack[:] = [""]
    _switch("")
    yield


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """Sum the phases' durations and keep the worst outcome; an xfail counts as skipped."""
    record = _records.get(report.nodeid)
    if record is None:  # the xdist controller, which also sees the workers' reports
        return
    record["seconds"] += report.duration
    if report.failed:
        record["outcome"] = "failed"
    elif report.skipped and record["outcome"] == "passed":
        record["outcome"] = "skipped"


def pytest_sessionfinish(session: pytest.Session) -> None:
    out = os.environ.get("VOCAL_TEST_AUDIT_OUT")
    if not out or not _records:
        return
    worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
    path = Path(out) / f"fixtures-{worker}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as handle:
        for record in _records.values():
            spawned = record["test"] in _spawned or any(c in _spawned for c in record["fixtures"])
            handle.write(json.dumps({**record, "subprocess": spawned}) + "\n")
