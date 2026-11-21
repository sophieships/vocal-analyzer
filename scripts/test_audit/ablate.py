"""Mutation ablation: decide which coverage-redundant tests can be deleted.

Coverage says which code a test runs, not what it checks, so the greedy cover's
leftovers (``candidates.txt`` from :mod:`scripts.test_audit.matrix`) are only
candidates. This script runs mutants through :mod:`scripts.test_audit.mutation` for one
wave of candidates (``--tests``: the candidates under some test paths):

1. ``control``: every involved test once with no mutant active, through the same
   trampolines; a test that fails here neither counts as a killer nor is deleted.
2. ``keep``: each mutant on a line a wave candidate runs, against the kept tests that run
   its line, fastest first, at most ``--max-tests`` of them, stopping at the first failure.
   Kept tests are the passing tests that are no candidate in any wave, so deleting
   several waves' results together stays safe.
3. ``drop``: each mutant the kept tests miss, against every wave candidate on its line.
4. ``report``: the candidates needed to kill what the kept tests miss are re-added by a
   greedy cover over those mutants; every other wave candidate can be deleted without
   losing an arc or a killed mutant. Mutants nobody killed are listed as survivors, and
   functions whose stub mutants nobody noticed as pseudo-tested.

The cap and the per-line sample (``--per-line`` mutmut mutants per line, plus every stub)
bound the cost. The cap can only add kills the kept tests miss, so it errs toward keeping
candidates; it also means a survivor is unkilled by the kept tests that ran, which
lists it as a gap more often than a full run would.

Tests that start a subprocess, carry a frontend or node marker, or exercise the Rust
binding check code the Python mutants cannot reach, so they are never candidates. Each
phase resumes where an interrupted run stopped.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import os
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import sparse

from scripts.test_audit.mutation import STUB_PREFIX, mutated_source, run_plan

EXCLUDED_MARKERS = {"frontend", "requires_node", "live_python", "performance"}
EXCLUDED_PATHS = ("tests/test_rust_core/", "tests/e2e/")
RUST_BINDING = "vocal_analyzer_core"


def module_name(relative: str) -> str:
    """``src/vocal_analyzer/a/b.py`` is ``vocal_analyzer.a.b``; packages drop ``__init__``."""
    parts = Path(relative.removeprefix("src/")).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _function_nodes(tree: ast.AST) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    """Top-level functions by name and methods by ``Class.method``, as mutmut mangles them."""
    found: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}

    def visit(node: ast.AST, owner: str | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found.setdefault(f"{owner}.{child.name}" if owner else child.name, child)
            elif isinstance(child, ast.ClassDef):
                visit(child, child.name)

    visit(tree, None)
    return found


def _start(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    return min([node.lineno, *(d.lineno for d in node.decorator_list)])


def _statement_line(function: ast.AST, line: int) -> int:
    """The first line of the innermost statement holding ``line`` (coverage reports those)."""
    starts = [
        node.lineno
        for node in ast.walk(function)
        if isinstance(node, ast.stmt) and node.lineno <= line <= (node.end_lineno or node.lineno)
    ]
    return max([getattr(function, "lineno", line), *starts])


def _original_key(mangled: str) -> str:
    """``x_f`` is ``f``; ``xǁCǁm`` is ``C.m``."""
    if mangled.startswith("xǁ"):
        _, cls, method = mangled.split("ǁ", 2)
        return f"{cls}.{method}"
    return mangled.removeprefix("x_")


def locate_mutants(path: Path, cache: Path) -> list[dict[str, object]]:
    """Name every mutant of one file with the original line and function it changes."""
    source, names = mutated_source(path, cache)
    if not names:
        return []
    generated = _function_nodes(ast.parse(source))
    lines = source.splitlines()
    original_tree = ast.parse(path.read_text())
    originals = _function_nodes(original_tree)

    def body(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
        return lines[_start(node) - 1 : node.end_lineno][1:]

    located = []
    for name in names:
        mangled, _, rest = name.partition("__mutmut_")
        key = _original_key(mangled)
        cls = key.rpartition(".")[0]
        orig = generated.get(f"{cls}.{mangled}__mutmut_orig" if cls else f"{mangled}__mutmut_orig")
        original = originals.get(key)
        if orig is None or original is None:
            continue
        if rest.startswith(STUB_PREFIX.strip("_")):
            line, kind = original.lineno, "stub"
        else:
            mutant = generated.get(f"{cls}.{name}" if cls else name)
            if mutant is None:
                continue
            offset = next(
                (
                    i
                    for i, (a, b) in enumerate(zip(body(orig), body(mutant), strict=False))
                    if a != b
                ),
                0,
            )
            line = _statement_line(original, _start(original) + 1 + offset)
            kind = "mutmut"
        located.append(
            {
                "mutant": name,
                "line": line,
                "function": key,
                "kind": kind,
                "function_start": original.lineno,
            }
        )
    return located


def rust_binding_lines(root: Path, files: list[str]) -> dict[str, set[int]]:
    """Body lines of every function that names the Rust binding module, by file."""
    found: dict[str, set[int]] = defaultdict(set)
    for relative in files:
        source = (root / relative).read_text()
        if RUST_BINDING not in source:
            continue
        for node in _function_nodes(ast.parse(source)).values():
            if RUST_BINDING in ast.unparse(node):
                found[relative].update(range(node.body[0].lineno, (node.end_lineno or 0) + 1))
    return found


def sample_per_line(located: list[dict[str, object]], per_line: int) -> list[dict[str, object]]:
    """Keep every stub mutant and ``per_line`` mutmut mutants per line, chosen by name hash."""
    if per_line <= 0:
        return located
    by_line: dict[object, list[dict[str, object]]] = defaultdict(list)
    for m in located:
        if m["kind"] == "mutmut":
            by_line[m["line"]].append(m)
    chosen = {
        id(m)
        for group in by_line.values()
        for m in sorted(group, key=lambda m: hashlib.sha1(str(m["mutant"]).encode()).hexdigest())[
            :per_line
        ]
    }
    return [m for m in located if m["kind"] == "stub" or id(m) in chosen]


class Audit:
    def __init__(self, matrix_dir: Path, out: Path, root: Path) -> None:
        self.root = root
        self.out = out
        data = np.load(matrix_dir / "matrix.npz")
        self.tests = [str(t) for t in data["tests"]]
        self.files = [str(f) for f in data["files"]]
        self.covered = sparse.load_npz(matrix_dir / "covered.npz").tocsc()
        self.arc_file, self.arc_from, self.arc_to = (
            data["arc_file"],
            data["arc_from"],
            data["arc_to"],
        )
        self.passing = data["passing"]
        with (matrix_dir / "tests.csv").open() as handle:
            self.rows = {row["test"]: row for row in csv.DictReader(handle)}
        self.candidates = set((matrix_dir / "candidates.txt").read_text().split())

    def line_tests(self) -> dict[tuple[int, int], np.ndarray]:
        """Which tests run each (file, line), from the arcs that start or end there."""
        by_line: dict[tuple[int, int], set[int]] = defaultdict(set)
        for arc in range(self.covered.shape[1]):
            holders = self.covered.indices[self.covered.indptr[arc] : self.covered.indptr[arc + 1]]
            if not len(holders):
                continue
            for line in (self.arc_from[arc], self.arc_to[arc]):
                if line > 0:
                    by_line[(int(self.arc_file[arc]), int(line))].update(holders.tolist())
        return {key: np.array(sorted(value)) for key, value in by_line.items()}

    def eligible(self, rust_tests: set[int]) -> np.ndarray:
        ok = np.zeros(len(self.tests), dtype=bool)
        for i, test in enumerate(self.tests):
            row = self.rows[test]
            markers = set(filter(None, row.get("markers", "").split(";")))
            ok[i] = (
                test in self.candidates
                and row.get("subprocess") != "1"
                and not markers & EXCLUDED_MARKERS
                and not test.startswith(EXCLUDED_PATHS)
                and i not in rust_tests
            )
        return ok


def greedy(needed: dict[str, set[str]], cost: dict[str, float]) -> set[str]:
    """Smallest-cost set of tests that kills every mutant in ``needed`` (mutant -> killers)."""
    remaining = {m: k for m, k in needed.items() if k}
    chosen: set[str] = set()
    while remaining:
        counts: dict[str, int] = defaultdict(int)
        for killers in remaining.values():
            for test in killers:
                counts[test] += 1
        best = max(counts, key=lambda t: counts[t] / (cost.get(t, 0.0) + 0.05))
        chosen.add(best)
        remaining = {m: k for m, k in remaining.items() if best not in k}
    return chosen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--matrix", type=Path, required=True, help="matrix.py output directory")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument(
        "--tests", nargs="*", default=[], help="decide only the candidates under these test paths"
    )
    parser.add_argument(
        "--only",
        nargs="*",
        default=[],
        help="mutate only files under these path prefixes; candidates that run others stay",
    )
    parser.add_argument(
        "--max-tests", type=int, default=20, help="kept tests each mutant runs, fastest first"
    )
    parser.add_argument(
        "--per-line", type=int, default=2, help="mutmut mutants sampled per line; 0 runs all"
    )
    args = parser.parse_args(argv)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    audit = Audit(args.matrix, out, args.root)
    cache = out / "mutant-cache"
    by_line = audit.line_tests()
    file_index = {f: i for i, f in enumerate(audit.files)}
    rows = audit.covered.tocsr()

    def files_run(i: int) -> set[int]:
        return set(audit.arc_file[rows.indices[rows.indptr[i] : rows.indptr[i + 1]]].tolist())

    rust_tests: set[int] = set()
    for relative, lines in rust_binding_lines(args.root, audit.files).items():
        for line in lines:
            rust_tests.update(by_line.get((file_index[relative], line), np.array([], int)).tolist())
    eligible = audit.eligible(rust_tests)
    # Every candidate stays out of the kept set, so waves over different test paths decide
    # their deletions independently of each other.
    keep = audit.passing & ~eligible
    wave = eligible.copy()
    if args.tests:
        wave &= np.array([t.startswith(tuple(args.tests)) for t in audit.tests])
    mutable = np.array(
        [
            f.endswith(".py") and (not args.only or f.startswith(tuple(args.only)))
            for f in audit.files
        ]
    )
    for i in np.flatnonzero(wave):
        # A candidate is decided only when every file it runs gets mutants.
        wave[i] = bool(mutable[sorted(files_run(i))].all())
    touched = sorted(set().union(*(files_run(i) for i in np.flatnonzero(wave))))
    targets = [audit.files[f] for f in touched]

    with ProcessPoolExecutor() as pool:
        located = dict(
            zip(
                targets,
                pool.map(locate_mutants, [args.root / f for f in targets], [cache] * len(targets)),
                strict=True,
            )
        )
    mutate = out / "mutate.json"
    mutate.write_text(
        json.dumps(
            {
                "modules": {
                    module_name(f): str((args.root / f).resolve()) for f in targets if located[f]
                },
                "cache": str(cache.resolve()),
            }
        )
    )

    # Which tests run each mutant's line; a stub changes the whole function.
    function_tests: dict[tuple[str, str], set[int]] = defaultdict(set)
    for relative, found in located.items():
        for m in found:
            function_tests[(relative, str(m["function"]))].update(
                by_line.get((file_index[relative], int(m["line"])), np.array([], int)).tolist()
            )
    mutants: dict[str, dict[str, object]] = {}
    for relative, found in located.items():
        module = module_name(relative)
        for m in sample_per_line(found, args.per_line):
            if m["kind"] == "stub":
                tests = function_tests.get((relative, str(m["function"])), set())
            else:
                tests = set(
                    by_line.get((file_index[relative], int(m["line"])), np.array([], int)).tolist()
                )
            if any(wave[i] for i in tests):
                mutants[f"{module}.{m['mutant']}"] = {**m, "file": relative, "tests": sorted(tests)}
    (out / "mutants.json").write_text(json.dumps(mutants))

    durations = {t: float(audit.rows[t]["seconds"]) for t in audit.tests}
    order = sorted(range(len(audit.tests)), key=lambda i: durations[audit.tests[i]])
    rank = {i: n for n, i in enumerate(order)}

    def ranked(m: dict[str, object], mask: np.ndarray) -> list[int]:
        return sorted((i for i in m["tests"] if mask[i]), key=rank.__getitem__)  # type: ignore[attr-defined]

    # The control run covers what the mutant runs can use: each mutant's fastest kept tests
    # (with a margin for tests that fail without a mutant) and every candidate on its line.
    involved = sorted(
        {
            i
            for m in mutants.values()
            for i in ranked(m, keep)[: args.max_tests + 5] + ranked(m, wave)
        },
        key=rank.__getitem__,
    )

    def timeout(tests: list[str], seconds: dict[str, float]) -> float:
        return 30.0 + 5.0 * sum(seconds.get(t, durations[t]) for t in tests)

    chunks = [involved[i :: args.jobs * 4] for i in range(args.jobs * 4)]
    control = run_plan(
        "control",
        [
            {
                "id": f"control-{n}",
                "mutant": "",
                "mode": "all",
                "tests": [audit.tests[i] for i in chunk],
                "timeout": 600 + 10 * len(chunk),
            }
            for n, chunk in enumerate(chunks)
            if chunk
        ],
        out,
        mutate,
        args.jobs,
        args.root,
    )
    control_seconds = {
        o["test"]: float(o.get("seconds", 0.0)) for r in control for o in r["outcomes"]
    }
    control_ok = {o["test"] for r in control for o in r["outcomes"] if not o["failed"]}

    def tests_of(m: dict[str, object], mask: np.ndarray) -> list[str]:
        return [audit.tests[i] for i in ranked(m, mask) if audit.tests[i] in control_ok]

    keep_plan = []
    for name, m in mutants.items():
        tests = tests_of(m, keep)[: args.max_tests]
        if tests:
            keep_plan.append(
                {
                    "mutant": name,
                    "mode": "first",
                    "tests": tests,
                    "timeout": timeout(tests, control_seconds),
                }
            )
    keep_results = run_plan("keep", keep_plan, out, mutate, args.jobs, args.root)
    killed_by_keep = {r["mutant"] for r in keep_results if any(o["failed"] for o in r["outcomes"])}

    drop_plan = []
    for name, m in mutants.items():
        tests = tests_of(m, wave)
        if name not in killed_by_keep and tests:
            drop_plan.append(
                {
                    "mutant": name,
                    "mode": "all",
                    "tests": tests,
                    "timeout": timeout(tests, control_seconds),
                }
            )
    drop_results = run_plan("drop", drop_plan, out, mutate, args.jobs, args.root)
    killers = {r["mutant"]: {o["test"] for o in r["outcomes"] if o["failed"]} for r in drop_results}

    needed = greedy(killers, durations)
    wave_tests = {audit.tests[i] for i in np.flatnonzero(wave)}
    decided = wave_tests & control_ok
    deletable = sorted(decided - needed)
    survivors = sorted(
        name for name in mutants if name not in killed_by_keep and not killers.get(name)
    )
    stubs: dict[tuple[object, object], list[int]] = defaultdict(lambda: [0, 0])
    for name, m in mutants.items():
        if m["kind"] == "stub":
            stubs[(m["file"], m["function"])][1] += 1
            stubs[(m["file"], m["function"])][0] += name in survivors
    report = {
        "tests": args.tests,
        "only": args.only,
        "max_tests": args.max_tests,
        "per_line": args.per_line,
        "mutants": len(mutants),
        "killed_by_kept_tests": len(killed_by_keep),
        "killed_only_by_candidates": len([k for k in killers.values() if k]),
        "survivors": len(survivors),
        "candidates": len(wave_tests),
        "undecided": len(wave_tests - decided),
        "candidates_needed": len(needed),
        "deletable": len(deletable),
        "deletable_seconds": round(sum(durations[t] for t in deletable), 1),
    }
    (out / "deletable.txt").write_text("".join(f"{t}\n" for t in deletable))
    (out / "undecided.txt").write_text("".join(f"{t}\n" for t in sorted(wave_tests - decided)))
    (out / "needed.txt").write_text(
        "".join(f"{t}\t{sum(t in k for k in killers.values())}\n" for t in sorted(needed))
    )
    (out / "survivors.txt").write_text(
        "".join(f"{mutants[n]['file']}:{mutants[n]['line']}\t{n}\n" for n in survivors)
    )
    (out / "pseudo-tested.txt").write_text(
        "".join(
            f"{file}\t{function}\t{alive}/{total} stubs unnoticed\n"
            for (file, function), (alive, total) in sorted(stubs.items(), key=str)
            if alive
        )
    )
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
