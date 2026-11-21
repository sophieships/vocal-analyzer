"""Pytest plugin: run chosen tests against chosen mutants and record which tests fail.

mutmut generates the mutants: each function becomes a trampoline that calls the
original or one mutated copy, picked at call time. This plugin loads those trampolined
modules in place of the originals through an import hook, so tests run in the real
checkout with its data files and nothing is copied. Next to mutmut's mutants it adds
*stub* mutants, whose whole body returns a constant (extreme mutation): a function whose
stubs no test notices is executed by the suite but not checked by it.

After collection the plugin replaces pytest's run loop. For each entry of the plan it
forks a child, activates the entry's mutant, runs the entry's tests in order and
reports each outcome; mode ``first`` stops at the first failing test. The empty mutant
name is the control run. Run it without xdist; ``--audit-jobs`` children run at once.

Environment (read when the plugin is imported, before conftest files import the code):

- ``VOCAL_TEST_AUDIT_MUTATE``: JSON file with ``{"modules": {name: path}, "cache": dir}``
  naming the modules to load mutated; :func:`mutated_source` writes the cache.
- ``VOCAL_TEST_AUDIT_PLAN``: JSON lines ``{"id", "mutant", "tests", "mode", "timeout"}``;
  ``id`` defaults to the mutant name, and entries already in the results file are skipped,
  so an interrupted run resumes.
- ``VOCAL_TEST_AUDIT_RESULTS``: JSON lines file the parent appends results to.

:func:`run_plan` sets these and starts the pytest process.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.abc
import importlib.machinery
import importlib.util
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

STUB_PREFIX = "_stub_"

#: Constants a stub returns, by the outer name of the function's return annotation.
STUB_VALUES = {
    "bool": ["True", "False"],
    "int": ["0", "1"],
    "float": ["0.0", "1.0"],
    "str": ["''", "'A'"],
    "list": ["[]"],
    "Sequence": ["[]"],
    "Iterable": ["[]"],
    "dict": ["{}"],
    "Mapping": ["{}"],
    "tuple": ["()"],
    "set": ["set()"],
    "frozenset": ["frozenset()"],
}


def _annotation_names(node: ast.expr | None) -> list[str]:
    """Outer names in a return annotation: ``int | None`` gives ``["int", "None"]``."""
    if node is None:
        return []
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _annotation_names(node.left) + _annotation_names(node.right)
    if isinstance(node, ast.Constant):
        if node.value is None:
            return ["None"]
        if isinstance(node.value, str):
            try:
                return _annotation_names(ast.parse(node.value, mode="eval").body)
            except SyntaxError:
                return []
    if isinstance(node, ast.Subscript):
        return _annotation_names(node.value)
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, ast.Name):
        return [node.id]
    return []


def stub_bodies(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Return the stub definitions (without names) to try for one function."""
    generator = any(
        isinstance(n, (ast.Yield, ast.YieldFrom))
        for n in ast.walk(function)
        if not isinstance(n, ast.Lambda)
    )
    if isinstance(function, ast.AsyncFunctionDef):
        return (
            ["async def {name}(*args, **kwargs):\n    return\n    yield\n"]
            if generator
            else ["async def {name}(*args, **kwargs):\n    return None\n"]
        )
    if generator:
        return ["def {name}(*args, **kwargs):\n    return iter(())\n"]
    values = ["None"]
    for name in _annotation_names(function.returns):
        values.extend(v for v in STUB_VALUES.get(name, []) if v not in values)
    return [f"def {{name}}(*args, **kwargs):\n    return {value}\n" for value in values]


def add_stub_mutants(code: str) -> tuple[str, list[str]]:
    """Append stub mutants for every trampolined function in mutmut's output."""
    tree = ast.parse(code)
    origs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    classmethods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.endswith("__mutmut_orig"):
                origs[node.name.removesuffix("_orig")] = node
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and getattr(decorator.func, "id", "") == "_mutmut_mutated"
                    and any(k.arg == "is_classmethod" for k in decorator.keywords)
                ):
                    classmethods.add(node.name)
    lines = [code.rstrip("\n"), ""]
    names = []
    for prefix, orig in origs.items():
        if prefix.rpartition("ǁ")[2].removesuffix("__mutmut") in classmethods:
            continue  # the trampoline looks classmethod mutants up on the class
        for n, body in enumerate(stub_bodies(orig), start=1):
            name = f"{prefix}{STUB_PREFIX}{n}"
            lines.append(body.replace("{name}", name))
            lines.append(f"mutants_{prefix}[{name!r}] = {name}\n")
            names.append(name)
    return "\n".join(lines), names


def mutated_source(path: Path, cache: Path) -> tuple[str, list[str]]:
    """Return mutmut's trampolined source for ``path`` plus stubs, and the mutant names."""
    code = path.read_text()
    key = hashlib.sha256(code.encode()).hexdigest()[:16]
    cached = cache / f"{path.stem}-{key}.json"
    if cached.exists():
        data = json.loads(cached.read_text())
        return data["code"], data["mutants"]
    import mutmut.configuration
    from mutmut.mutation.file_mutation import mutate_file_contents

    if mutmut.configuration._config is None:
        mutmut.configuration._config = type("Config", (), {"do_not_mutate_patterns": []})()
    mutated = mutate_file_contents(str(path), code)
    if not mutated.mutant_names:
        source, names = code, []
    else:
        source, stubs = add_stub_mutants(mutated.code)
        names = [*mutated.mutant_names, *stubs]
    cache.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps({"code": source, "mutants": names}))
    return source, names


def run_plan(
    name: str, plan: list[dict[str, object]], out: Path, mutate: Path, jobs: int, root: Path
) -> list[dict[str, object]]:
    """Run one plan through this plugin in a fresh pytest process and return its results.

    Writes ``<name>.plan.jsonl`` and ``<name>.results.jsonl`` in ``out``; a rerun resumes.
    """
    plan_path = out / f"{name}.plan.jsonl"
    results = out / f"{name}.results.jsonl"
    plan_path.write_text("".join(json.dumps(entry) + "\n" for entry in plan))
    tests = sorted({t for entry in plan for t in entry["tests"]})  # type: ignore[attr-defined]
    if tests:
        files = sorted({t.split("::")[0] for t in tests})
        # A mutant in the path helpers can defeat tests/conftest.py's isolation, so the run
        # gets its own home, XDG and data directories as a second line.
        sandbox = (out / "sandbox").resolve()
        homes = {
            "HOME": "home",
            "XDG_CONFIG_HOME": "home/.config",
            "XDG_DATA_HOME": "home/.local/share",
            "XDG_CACHE_HOME": "home/.cache",
            "XDG_STATE_HOME": "home/.local/state",
            "VOCAL_ANALYZER_DATA_DIR": "data",
            "VOCAL_ANALYZER_CONFIG_DIR": "config",
        }
        for directory in homes.values():
            (sandbox / directory).mkdir(parents=True, exist_ok=True)
        env = {
            **os.environ,
            **{key: str(sandbox / directory) for key, directory in homes.items()},
            "VOCAL_TEST_AUDIT_MUTATE": str(mutate),
            "VOCAL_TEST_AUDIT_PLAN": str(plan_path),
            "VOCAL_TEST_AUDIT_RESULTS": str(results),
            "OBJC_DISABLE_INITIALIZE_FORK_SAFETY": "YES",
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
            "--audit-jobs",
            str(jobs),
            *files,
        ]
        subprocess.run(command, cwd=root, env=env, check=False)
    if not results.exists():
        return []
    return [json.loads(line) for line in results.read_text().splitlines()]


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


def _install_finder() -> None:
    config = os.environ.get("VOCAL_TEST_AUDIT_MUTATE")
    if not config:
        return
    data = json.loads(Path(config).read_text())
    sys.meta_path.insert(0, _MutatedFinder(data["modules"], Path(data["cache"])))


_install_finder()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--audit-jobs", type=int, default=4, help="mutant children run at once")


def _set_mutant(name: str) -> None:
    from mutmut.mutation.trampoline import set_mutant_under_test

    set_mutant_under_test(name)


def _run_entry(
    session: pytest.Session, items: dict[str, pytest.Item], entry: dict[str, Any], progress: Path
) -> None:
    """Child process: activate the mutant and run the entry's tests, one line per test."""
    _set_mutant(entry["mutant"])
    tests = [items[t] for t in entry["tests"] if t in items]
    with progress.open("a") as handle:
        for index, item in enumerate(tests):
            nextitem = tests[index + 1] if index + 1 < len(tests) else None
            started = time.monotonic()
            reports = _run_item(item, nextitem)
            failed = any(r.failed for r in reports)
            handle.write(
                json.dumps(
                    {
                        "test": item.nodeid,
                        "failed": failed,
                        "seconds": round(time.monotonic() - started, 3),
                    }
                )
                + "\n"
            )
            handle.flush()
            if failed and entry.get("mode") == "first":
                session._setupstate.teardown_exact(None)
                break


def _run_item(item: pytest.Item, nextitem: pytest.Item | None) -> list[pytest.TestReport]:
    from _pytest.runner import runtestprotocol

    return runtestprotocol(item, nextitem=nextitem, log=False)


def _finish(entry: dict[str, Any], progress: Path, status: str, results: Path) -> None:
    lines = progress.read_text().splitlines() if progress.exists() else []
    outcomes = [json.loads(line) for line in lines]
    done = {o["test"] for o in outcomes}
    if status == "timeout":
        hung = next((t for t in entry["tests"] if t not in done), None)
        if hung is not None:
            outcomes.append({"test": hung, "failed": True, "timeout": True})
    with results.open("a") as handle:
        handle.write(
            json.dumps(
                {
                    "id": entry.get("id", entry["mutant"]),
                    "mutant": entry["mutant"],
                    "status": status,
                    "outcomes": outcomes,
                }
            )
            + "\n"
        )
    progress.unlink(missing_ok=True)


def pytest_runtestloop(session: pytest.Session) -> bool | None:
    plan_path = os.environ.get("VOCAL_TEST_AUDIT_PLAN")
    if not plan_path:
        return None
    results = Path(os.environ["VOCAL_TEST_AUDIT_RESULTS"])
    finished = set()
    if results.exists():
        finished = {json.loads(line)["id"] for line in results.read_text().splitlines()}
    plan = [json.loads(line) for line in Path(plan_path).read_text().splitlines()]
    plan = [entry for entry in plan if entry.get("id", entry["mutant"]) not in finished]
    items = {item.nodeid: item for item in session.items}
    jobs = session.config.getoption("--audit-jobs")
    work = results.parent / f"{results.stem}.progress"
    work.mkdir(parents=True, exist_ok=True)
    running: dict[int, tuple[dict[str, Any], float, Path]] = {}
    pending = list(reversed(plan))
    total = len(plan)
    while pending or running:
        while pending and len(running) < jobs:
            entry = pending.pop()
            progress = work / f"{len(pending)}.jsonl"
            progress.unlink(missing_ok=True)
            pid = os.fork()
            if pid == 0:
                status = 0
                try:
                    _run_entry(session, items, entry, progress)
                except BaseException:  # the child must never return into pytest
                    status = 1
                os._exit(status)
            running[pid] = (entry, time.monotonic(), progress)
        pid, status = os.waitpid(-1, os.WNOHANG)
        if pid == 0:
            now = time.monotonic()
            for child, (entry, started, progress) in list(running.items()):
                if now - started > entry.get("timeout", 120):
                    os.kill(child, signal.SIGKILL)
                    os.waitpid(child, 0)
                    del running[child]
                    _finish(entry, progress, "timeout", results)
            time.sleep(0.02)
            continue
        entry, _, progress = running.pop(pid)
        code = os.waitstatus_to_exitcode(status)
        _finish(entry, progress, "ok" if code == 0 else f"exit {code}", results)
        done = total - len(pending) - len(running)
        if done % 200 == 0:
            print(f"test-audit: {done}/{total} mutants", file=sys.stderr, flush=True)
    return True
