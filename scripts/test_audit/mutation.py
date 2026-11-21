"""Pytest plugin: run chosen tests against chosen mutants and record which tests fail.

This plugin loads the trampolined modules of :mod:`scripts.test_audit.mutants` in place
of the originals through an import hook, so tests run in the real checkout with its data
files and nothing is copied.

After collection the plugin replaces pytest's run loop. For each entry of the plan it
forks a child, activates the entry's mutant, runs the entry's tests in order and
reports each outcome: ``passed``, ``failed``, ``skipped`` or ``xfailed`` (a non-strict
xfail that passes is ``passed``). Mode ``first`` stops at the first failing test. A test
that crashes the child or outlives the entry's timeout gets the outcome ``crashed`` or
``timeout``, and in mode ``all`` a new child runs the tests after it. A test that ends the
child with status 0 gets ``exited``, which kills nothing (plain pytest would exit 0 too),
and the tests after it run in either mode. The empty mutant name is the control run. Run
it without xdist; ``--audit-jobs`` children run at once.

Environment (read when the plugin is imported, before conftest files import the code):

- ``VOCAL_TEST_AUDIT_MUTATE``: JSON file with ``{"modules": {name: path}, "cache": dir}``
  naming the modules to load mutated; :func:`mutated_source` writes the cache.
- ``VOCAL_TEST_AUDIT_PLAN``: JSON lines ``{"mutant", "tests", "mode", "timeout"}``. An
  entry whose mutant, mode and tests match a result already in the results file is
  skipped, so an interrupted run resumes, unless that result has a ``timeout`` outcome
  under a shorter timeout than planned (0 for results that store none).
- ``VOCAL_TEST_AUDIT_RESULTS``: JSON lines file the parent appends results to: each
  entry's mutant, mode, tests and timeout with its ``status`` and ``outcomes``.
- ``VOCAL_TEST_AUDIT_COLLECT``: JSON file to write after collection, in place of a plan:
  with every mutated function reporting its calls, which calls test code made while each
  test file was collected (keyed by the file), while a conftest was imported (by the
  conftest's path) or elsewhere before the tests ran (by ``""``). A call is test code's
  when, going outward from it, a file under ``tests/`` comes before any module body; a
  library module calling one in its own body as it is imported is left out.

:func:`run_plan` and :func:`collection_hits` set these and start the pytest process.
"""

from __future__ import annotations

import functools
import importlib.abc
import importlib.machinery
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Generator
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType, ModuleType
from typing import Any

import pytest

from scripts.test_audit.mutants import mutated_source

#: Test outcomes that kill a mutant whatever the test did before.
FAILURES = frozenset({"failed", "crashed", "timeout"})

#: Directories the run and each mutant child get fresh, by environment variable: a mutant
#: in the path helpers can defeat tests/conftest.py's isolation, and one mutant's writes
#: must not reach the next.
HOMES = {
    "HOME": "home",
    "XDG_CONFIG_HOME": "home/.config",
    "XDG_DATA_HOME": "home/.local/share",
    "XDG_CACHE_HOME": "home/.cache",
    "XDG_STATE_HOME": "home/.local/state",
    "VOCAL_ANALYZER_DATA_DIR": "data",
    "VOCAL_ANALYZER_CONFIG_DIR": "config",
}


def _sandbox(root: Path) -> dict[str, str]:
    """Create the :data:`HOMES` directories under ``root`` and return their variables."""
    root = root.resolve()
    for directory in HOMES.values():
        (root / directory).mkdir(parents=True, exist_ok=True)
    return {key: str(root / directory) for key, directory in HOMES.items()}


def _remove(directory: Path) -> None:
    if directory.exists():
        shutil.rmtree(directory)


def _key(entry: dict[str, Any]) -> str:
    return json.dumps([entry["mutant"], entry["mode"], entry["tests"]])


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _deadline(entry: dict[str, Any]) -> float:
    return float(entry.get("timeout", 120))


def _reusable(plan: list[dict[str, Any]], results: Path) -> dict[str, dict[str, Any]]:
    """The stored result each plan entry reuses, by key (see the module doc)."""
    planned = {_key(entry): _deadline(entry) for entry in plan}
    found = {}
    for result in _jsonl(results):
        key = _key(result)
        timed_out = any(o["outcome"] == "timeout" for o in result["outcomes"])
        if key in planned and (not timed_out or result.get("timeout", 0) >= planned[key]):
            found[key] = result
    return found


def _pytest(out: Path, mutate: Path, root: Path, env: dict[str, str], args: list[str]) -> None:
    """Run pytest with this plugin and ``env`` on ``args``, in a fresh sandbox under ``out``."""
    _remove(out / "sandbox")  # paths bound at collection must not see an earlier run's files
    environment = {
        **os.environ,
        **_sandbox(out / "sandbox"),
        "VOCAL_TEST_AUDIT_MUTATE": str(mutate),
        "OBJC_DISABLE_INITIALIZE_FORK_SAFETY": "YES",
        **env,
    }
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "scripts.test_audit.mutation",
        "-p",
        "no:xdist",
        "-p",
        "no:cacheprovider",
        "-m",
        "not performance",
        *args,
    ]
    subprocess.run(command, cwd=root, env=environment, check=True)


def run_plan(
    name: str, plan: list[dict[str, Any]], out: Path, mutate: Path, jobs: int, root: Path
) -> list[dict[str, Any]]:
    """Run one plan through this plugin in a fresh pytest process and return its results.

    Writes ``<name>.plan.jsonl`` and ``<name>.results.jsonl`` in ``out``; a rerun reuses
    the stored result of each entry whose mutant, mode and tests are unchanged, as the
    module doc says.
    """
    plan_path = out / f"{name}.plan.jsonl"
    results = out / f"{name}.results.jsonl"
    plan_path.write_text("".join(json.dumps(entry) + "\n" for entry in plan))
    tests = sorted({t for entry in plan for t in entry["tests"]})
    if tests:
        files = sorted({t.split("::")[0] for t in tests})
        env = {"VOCAL_TEST_AUDIT_PLAN": str(plan_path), "VOCAL_TEST_AUDIT_RESULTS": str(results)}
        _pytest(out, mutate, root, env, ["--audit-jobs", str(jobs), *files])
    return list(_reusable(plan, results).values())


def collection_hits(files: list[str], out: Path, mutate: Path, root: Path) -> dict[str, list[str]]:
    """Collect ``files`` only and return the mutated functions that ran, by where they ran
    (``VOCAL_TEST_AUDIT_COLLECT`` in the module doc), as ``module.x_function`` names."""
    hits = out / "collect.json"
    _pytest(out, mutate, root, {"VOCAL_TEST_AUDIT_COLLECT": str(hits)}, ["--collect-only", *files])
    found: dict[str, list[str]] = json.loads(hits.read_text())
    return found


class _MutatedLoader(importlib.abc.Loader):
    def __init__(self, path: Path, cache: Path) -> None:
        self.path = path
        self.cache = cache

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> ModuleType | None:
        return None

    def exec_module(self, module: ModuleType) -> None:
        source, _ = mutated_source(self.path, self.cache)
        exec(compile(source, str(self.path), "exec"), module.__dict__)


class _MutatedFinder(importlib.abc.MetaPathFinder):
    def __init__(self, modules: dict[str, str], cache: Path) -> None:
        self.modules = {name: Path(path) for name, path in modules.items()}
        self.cache = cache

    def find_spec(self, fullname: str, path: Any, target: Any = None) -> Any:
        source = self.modules.get(fullname)
        if source is None:
            return None
        spec = importlib.util.spec_from_file_location(
            fullname,
            source,
            loader=_MutatedLoader(source, self.cache),
            submodule_search_locations=[str(source.parent)]
            if source.name == "__init__.py"
            else None,
        )
        return spec


def _install_finder() -> _MutatedFinder:
    config = os.environ.get("VOCAL_TEST_AUDIT_MUTATE")
    if not config:
        return _MutatedFinder({}, Path())
    data = json.loads(Path(config).read_text())
    finder = _MutatedFinder(data["modules"], Path(data["cache"]))
    sys.meta_path.insert(0, finder)
    return finder


_FINDER = _install_finder()
#: Collect mode: the calls by where they ran, and the test file being collected.
_COLLECTED: dict[str, set[str]] = defaultdict(set)
_COLLECTING = [""]
_TESTS = os.path.join(os.path.realpath(os.getcwd()), "tests", "")  # pytest runs in the root


@functools.cache
def _in_tests(file: str) -> bool:
    return os.path.realpath(file).startswith(_TESTS)


def _record_hit(name: str, caller: str | None = None) -> None:
    """Collect mode: note a mutated function's call if test code made it (see the module doc)."""
    codes = []
    frame: FrameType | None = sys._getframe(1)
    while frame is not None:
        codes.append(frame.f_code)
        frame = frame.f_back
    side = next((c for c in codes if c.co_name == "<module>" or _in_tests(c.co_filename)), None)
    if side is None or not _in_tests(side.co_filename):
        return
    conftests = [
        c.co_filename
        for c in codes
        if c.co_name == "<module>" and os.path.basename(c.co_filename) == "conftest.py"
    ]
    _COLLECTED[conftests[0] if conftests else _COLLECTING[-1]].add(name)


if os.environ.get("VOCAL_TEST_AUDIT_COLLECT"):
    from mutmut.mutation import trampoline

    trampoline.record_trampoline_hit = _record_hit
    trampoline.set_mutant_under_test("stats")


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(
    collector: pytest.Collector,
) -> Generator[None, pytest.CollectReport, pytest.CollectReport]:
    in_file = collector.path.is_file()
    if in_file:
        _COLLECTING.append(collector.nodeid.split("::")[0])
    try:
        return (yield)
    finally:
        if in_file:
            _COLLECTING.pop()


@pytest.hookimpl(trylast=True)
def pytest_collection_finish(session: pytest.Session) -> None:
    out = os.environ.get("VOCAL_TEST_AUDIT_COLLECT")
    if not out:
        return
    _check_activation([])
    found: dict[str, set[str]] = defaultdict(set)
    for where, names in _COLLECTED.items():
        if os.path.isabs(where):  # a conftest; one outside the root counts for every file
            where = Path(os.path.relpath(where, session.config.rootpath)).as_posix()
            where = "" if where.startswith("..") else where
        found[where] |= names
    Path(out).write_text(json.dumps({where: sorted(names) for where, names in found.items()}))


def _check_activation(plan: list[dict[str, Any]]) -> None:
    """Refuse a plan whose mutants would not take effect, which would read as passes."""
    for name in _FINDER.modules:
        module = sys.modules.get(name)
        if module is not None and not isinstance(
            getattr(module, "__loader__", None), _MutatedLoader
        ):
            raise pytest.UsageError(
                f"{name} was imported before the mutation finder was installed, "
                "so its tests would run the original code"
            )
    wanted = {entry["mutant"] for entry in plan} - {""}
    known = {
        f"{module}.{mutant}"
        for module in {name.rpartition(".")[0] for name in wanted} & _FINDER.modules.keys()
        for mutant in mutated_source(_FINDER.modules[module], _FINDER.cache)[1]
    }
    if unknown := sorted(wanted - known):
        raise pytest.UsageError(f"unknown mutants: {', '.join(unknown)}")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--audit-jobs", type=int, default=4, help="mutant children run at once")


def _set_mutant(name: str) -> None:
    from mutmut.mutation.trampoline import set_mutant_under_test

    set_mutant_under_test(name)


@dataclass
class _Job:
    """One child's share of a plan entry, with what earlier children of the entry recorded."""

    entry: dict[str, Any]
    tests: list[str]
    outcomes: list[dict[str, Any]] = field(default_factory=list)
    statuses: list[str] = field(default_factory=list)


def _run_job(
    session: pytest.Session, items: dict[str, pytest.Item], job: _Job, progress: Path
) -> None:
    """Child process: activate the mutant and run the job's tests, writing each test's id
    before it runs and its outcome after, so the parent sees which test a crash hit."""
    os.environ.update(_sandbox(progress.with_suffix(".home")))
    _set_mutant(job.entry["mutant"])
    tests = [items[t] for t in job.tests if t in items]
    with progress.open("a") as handle:
        for index, item in enumerate(tests):
            nextitem = tests[index + 1] if index + 1 < len(tests) else None
            handle.write(json.dumps({"test": item.nodeid}) + "\n")
            handle.flush()
            started = time.monotonic()
            outcome = _outcome(_run_item(item, nextitem))
            seconds = round(time.monotonic() - started, 3)
            handle.write(json.dumps({"test": item.nodeid, "outcome": outcome, "seconds": seconds}))
            handle.write("\n")
            handle.flush()
            if outcome == "failed" and job.entry["mode"] == "first":
                session._setupstate.teardown_exact(None)
                break


def _run_item(item: pytest.Item, nextitem: pytest.Item | None) -> list[pytest.TestReport]:
    from _pytest.runner import runtestprotocol

    return runtestprotocol(item, nextitem=nextitem, log=False)


def _outcome(reports: list[pytest.TestReport]) -> str:
    if any(r.failed for r in reports):
        return "failed"
    if any(r.skipped for r in reports):
        return "xfailed" if any(hasattr(r, "wasxfail") for r in reports) else "skipped"
    return "passed"


def _finish(job: _Job, progress: Path, status: str, results: Path, pending: list[_Job]) -> None:
    """Record a child's outcomes, or queue a new child for the tests after a crashed one."""
    running = None
    for record in _jsonl(progress):
        if "outcome" in record:
            job.outcomes.append(record)
            running = None
        else:
            running = record["test"]
    progress.unlink(missing_ok=True)
    _remove(progress.with_suffix(".home"))
    job.statuses.append(status)
    if running is not None:
        outcome = "timeout" if status == "timeout" else "exited" if status == "ok" else "crashed"
        job.outcomes.append({"test": running, "outcome": outcome})
        rest = job.tests[job.tests.index(running) + 1 :]
        if rest and (job.entry["mode"] == "all" or outcome not in FAILURES):
            pending.append(_Job(job.entry, rest, job.outcomes, job.statuses))
            return
    entry = {key: job.entry[key] for key in ("mutant", "mode", "tests")}
    entry["timeout"] = _deadline(job.entry)
    with results.open("a") as handle:
        status = ", ".join(job.statuses)
        handle.write(json.dumps({**entry, "status": status, "outcomes": job.outcomes}) + "\n")


def pytest_runtestloop(session: pytest.Session) -> bool | None:
    plan_path = os.environ.get("VOCAL_TEST_AUDIT_PLAN")
    if not plan_path:
        return None
    results = Path(os.environ["VOCAL_TEST_AUDIT_RESULTS"])
    plan = _jsonl(Path(plan_path))
    reused = _reusable(plan, results)
    plan = [entry for entry in plan if _key(entry) not in reused]
    _check_activation(plan)
    items = {item.nodeid: item for item in session.items}
    jobs = session.config.getoption("--audit-jobs")
    work = results.parent / f"{results.stem}.progress"
    work.mkdir(parents=True, exist_ok=True)
    running: dict[int, tuple[_Job, float, Path]] = {}
    pending = [_Job(entry, entry["tests"]) for entry in reversed(plan)]
    total = len(plan)
    children = 0
    while pending or running:
        while pending and len(running) < jobs:
            job = pending.pop()
            children += 1
            progress = work / f"{children}.jsonl"
            progress.unlink(missing_ok=True)
            _remove(progress.with_suffix(".home"))
            pid = os.fork()
            if pid == 0:
                status = 0
                try:
                    _run_job(session, items, job, progress)
                except BaseException:  # the child must never return into pytest
                    status = 1
                os._exit(status)
            running[pid] = (job, time.monotonic(), progress)
        pid, status = os.waitpid(-1, os.WNOHANG)
        if pid == 0:
            now = time.monotonic()
            for child, (job, started, progress) in list(running.items()):
                if now - started > _deadline(job.entry):
                    os.kill(child, signal.SIGKILL)
                    os.waitpid(child, 0)
                    del running[child]
                    _finish(job, progress, "timeout", results, pending)
            time.sleep(0.02)
            continue
        job, _, progress = running.pop(pid)
        code = os.waitstatus_to_exitcode(status)
        _finish(job, progress, "ok" if code == 0 else f"exit {code}", results, pending)
        done = total - len(pending) - len(running)
        if done % 200 == 0:
            print(f"test-audit: {done}/{total} mutants", file=sys.stderr, flush=True)
    return True
