"""Pytest plugin: record coverage per test, crediting shared fixtures to every user.

Load it with ``-p scripts.test_audit.contexts`` next to ``--cov`` (and without
``--cov-context``). A test's setup, call and teardown run under the context ``<nodeid>|run``,
where ``<nodeid>`` is the pytest node id without the ``@<group>`` suffix xdist adds under
``--dist loadgroup``. A fixture wider than function scope runs once for many tests, so
each instance of it (one setup on one xdist worker) and its teardown run under their own
``fixture|<worker>:<n>|<id>`` context instead, and the plugin writes which instances each
test used to ``<VOCAL_TEST_AUDIT_OUT>/fixtures-<worker>.jsonl``, with the
test's outcome, duration and markers and whether the test or one of its shared fixtures
started a subprocess (seen through the interpreter's audit events).
:mod:`scripts.test_audit.matrix` joins the two.

Two cases are credited imprecisely. A shared instance's teardown branches go to every test
that used it, including tests whose actions did not decide them, so a test can look
coverage-redundant while it is the only one that drives a teardown branch; mutation
ablation runs each mutant against only the tests it names and so still sees what that test
checks. A fixture first fetched during a test's teardown is not credited to the test.
"""

from __future__ import annotations

import functools
import itertools
import json
import os
import sys
from collections.abc import Generator, Iterable
from pathlib import Path
from typing import Any

import coverage
import pytest

_records: dict[str, dict[str, Any]] = {}  # by item.nodeid, which the reports carry
_instance: dict[Any, str] = {}  # shared FixtureDef -> context of its latest instance
_needs: dict[str, set[str]] = {}  # instance -> instances its setup fetched by name
_stack: list[str] = [""]
_spawned: set[str] = set()
_SPAWN_EVENTS = {"subprocess.Popen", "os.system", "os.posix_spawn", "os.exec", "os.spawn"}
_setups = itertools.count()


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


def _worker() -> str:
    return os.environ.get("PYTEST_XDIST_WORKER", "main")


def fixture_context(fixturedef: Any, param_index: int | None) -> str:
    """Name a new instance of a shared fixture: each setup on each worker is a separate one."""
    suffix = "" if param_index is None else f"[{param_index}]"
    instance = f"{_worker()}:{next(_setups)}"
    return f"fixture|{instance}|{fixturedef.baseid}::{fixturedef.argname}{suffix}"


def _shared_instances(request: Any, fixturedefs: Iterable[Any]) -> set[str]:
    """The shared-fixture instances among ``fixturedefs``, with the overridden ones they request.

    ``request._fixture_defs`` keeps one fixture per name, so an overriding fixture that
    requests its own name hides the parent it got; walk up the override chain for those.
    """
    found: set[str] = set()
    for fixturedef in fixturedefs:
        chain = request._arg2fixturedefs[fixturedef.argname]
        position = chain.index(fixturedef)
        while position >= 0:
            fixturedef = chain[position]
            if fixturedef in _instance:
                found.add(_instance[fixturedef])
            position = position - 1 if fixturedef.argname in fixturedef.argnames else -1
    return found


def _with_needs(instances: set[str]) -> list[str]:
    """``instances`` and every instance their setups fetched, transitively."""
    found: set[str] = set()
    todo = list(instances)
    while todo:
        instance = todo.pop()
        if instance not in found:
            found.add(instance)
            todo.extend(_needs.get(instance, ()))
    return sorted(found)


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef: Any, request: Any) -> Generator[None, None, None]:
    if fixturedef.scope == "function":
        yield
        return
    index = request.param_index if hasattr(request, "param") else None
    context = _instance[fixturedef] = fixture_context(fixturedef, index)
    resolved = dict(request._fixture_defs)
    # A fixture's finalizers run last in, first out, so these two bracket its teardown.
    fixturedef.addfinalizer(_pop)
    _push(context)
    try:
        yield
    finally:
        _pop()
        fixturedef.addfinalizer(functools.partial(_push, context))
        # Fixtures this setup fetched with request.getfixturevalue(); a later test that
        # finds this instance cached does not fetch them again.
        fetched = [d for name, d in request._fixture_defs.items() if resolved.get(name) is not d]
        _needs[context] = _shared_instances(request, fetched)


def _node_id(item: pytest.Item) -> str:
    """The item's pytest node id; ``--dist loadgroup`` appends ``@<group>`` to ``item.nodeid``."""
    return f"{item.parent.nodeid}::{item.name}" if item.parent else item.nodeid


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item: pytest.Item) -> Generator[None, None, None]:
    test = _node_id(item)
    _records[item.nodeid] = {
        "test": test,
        "fixtures": [],
        "markers": sorted({mark.name for mark in item.iter_markers()}),
        "outcome": "passed",
        "seconds": 0.0,
    }
    _stack[:] = ["", f"{test}|run"]
    _switch(_stack[-1])
    yield


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item: pytest.Item) -> Generator[None, None, None]:
    # Every fixture the test resolved, including through request.getfixturevalue(), is
    # still set up here.
    request = getattr(item, "_request", None)
    if request:
        used = _shared_instances(request, request._fixture_defs.values())
        _records[item.nodeid]["fixtures"] = _with_needs(used)
    yield
    _stack[:] = [""]
    _switch("")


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
    path = Path(out) / f"fixtures-{_worker()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as handle:
        for record in _records.values():
            spawned = record["test"] in _spawned or any(c in _spawned for c in record["fixtures"])
            handle.write(json.dumps({**record, "subprocess": spawned}) + "\n")
