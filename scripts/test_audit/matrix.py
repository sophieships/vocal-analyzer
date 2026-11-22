"""Build the tests x branches matrix from a per-test coverage run.

Input is a coverage database recorded with :mod:`scripts.test_audit.contexts` and the
plugin's ``fixtures-*.jsonl`` files. A test covers the branches
(coverage.py arcs) that ran in its own context plus those of every shared fixture it
used. Only arcs inside function bodies count: module-level code runs once per process at
import, so which test it lands on is an accident of scheduling.

Outputs, in ``--out``:

- ``matrix.npz`` and ``covered.npz``: the tests and the boolean tests x arcs matrix, with
  the arc, file and function tables to look up which tests run a line.
- ``tests.csv``: one row per test: duration, outcome and arcs.
- ``no-coverage.txt``: passing tests with no measured Python branch (node, Rust and
  subprocess tests, and tests of code that runs only at import).
- ``unexecuted.txt``: functions and methods (not nested ones) in files the run imported
  whose body no passing test ran.
- ``summary.json``: the counts.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import sparse

#: Arcs at least this share of passing tests cover belong to autouse fixtures and imports
#: every test shares; they tell tests apart by nothing, so the analysis drops them.
ENVIRONMENT_SHARE = 0.9


@dataclass(frozen=True)
class Function:
    path: str
    qualname: str
    start: int  # first decorator or the def line
    end: int
    body: int  # first line of the body; decorators and the def line run at import


def function_spans(path: Path) -> list[Function]:
    """Return every function and method in a source file, outermost first."""
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return []
    found: list[Function] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{prefix}{child.name}"
                start = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                end = child.end_lineno or start
                found.append(Function(str(path), qualname, start, end, child.body[0].lineno))
                visit(child, f"{qualname}.<locals>.")
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            else:
                visit(child, prefix)

    visit(tree, "")
    return found


def innermost_function_by_line(functions: list[Function], line_count: int) -> np.ndarray:
    """Map each line number to the index of the innermost function holding it, or -1."""
    owner = np.full(line_count + 2, -1, dtype=np.int32)
    # Outer functions come first, so later (inner) spans overwrite them.
    for index, function in enumerate(functions):
        owner[function.body : function.end + 1] = index
    return owner


def read_test_records(directory: Path) -> dict[str, dict[str, object]]:
    """Each test's shared fixtures, outcome and duration."""
    records: dict[str, dict[str, object]] = {}
    for path in sorted(directory.glob("fixtures-*.jsonl")):
        for line in path.read_text().splitlines():
            row = json.loads(line)
            records[row["test"]] = row
    return records


@dataclass
class Matrix:
    tests: list[str]
    covered: sparse.csr_matrix  # tests x arcs, boolean
    arc_file: np.ndarray
    arc_from: np.ndarray
    arc_to: np.ndarray
    arc_function: np.ndarray
    files: list[str]
    functions: list[Function]


def build_matrix(
    coverage_db: Path,
    fixture_use: dict[str, list[str]],
    root: Path,
    exclude_prefixes: tuple[str, ...] = ("scripts/test_audit/",),
) -> Matrix:
    """Join run and fixture contexts into one row per test, keeping function-body arcs."""
    db = sqlite3.connect(coverage_db)
    contexts = dict(db.execute("select id, context from context"))
    file_rows = list(db.execute("select id, path from file"))

    files: list[str] = []
    functions: list[Function] = []
    owners: dict[int, tuple[int, np.ndarray]] = {}
    for file_id, path in file_rows:
        relative = (
            Path(path).resolve().relative_to(root.resolve()).as_posix()
            if Path(path).resolve().is_relative_to(root.resolve())
            else None
        )
        if relative is None or relative.startswith(exclude_prefixes):
            continue
        spans = function_spans(Path(path))
        line_count = max((f.end for f in spans), default=0)
        offset = len(functions)
        functions.extend(Function(relative, f.qualname, f.start, f.end, f.body) for f in spans)
        owner = innermost_function_by_line(spans, line_count)
        owner[owner >= 0] += offset
        owners[file_id] = (len(files), owner)
        files.append(relative)

    test_index = {nodeid: i for i, nodeid in enumerate(sorted(fixture_use))}
    tests = sorted(fixture_use)
    context_rows: dict[int, list[int]] = defaultdict(list)  # context id -> test indexes
    fixture_ids = {name: cid for cid, name in contexts.items() if name.startswith("fixture|")}
    for cid, name in contexts.items():
        if name.endswith("|run"):
            index = test_index.get(name.removesuffix("|run"))
            if index is not None:
                context_rows[cid].append(index)
    for nodeid, used in fixture_use.items():
        for fixture in used:
            cid = fixture_ids.get(fixture)
            if cid is not None:
                context_rows[cid].append(test_index[nodeid])

    arc_ids: dict[tuple[int, int, int], int] = {}
    arc_meta: list[tuple[int, int, int, int]] = []
    rows: list[int] = []
    cols: list[int] = []
    for file_id, cid, fromno, tono in db.execute(
        "select file_id, context_id, fromno, tono from arc"
    ):
        holders = context_rows.get(cid)
        if not holders or file_id not in owners:
            continue
        file_index, owner = owners[file_id]
        line = fromno if fromno > 0 else tono
        line = abs(line)
        function = int(owner[line]) if line < len(owner) else -1
        if function < 0:
            continue
        key = (file_id, fromno, tono)
        arc = arc_ids.get(key)
        if arc is None:
            arc = arc_ids[key] = len(arc_meta)
            arc_meta.append((file_index, fromno, tono, function))
        rows.extend(holders)
        cols.extend([arc] * len(holders))
    db.close()

    shape = (len(tests), len(arc_meta))
    data = np.ones(len(rows), dtype=bool)
    covered = sparse.csr_matrix((data, (rows, cols)), shape=shape, dtype=bool)
    covered.sum_duplicates()
    meta = np.array(arc_meta, dtype=np.int64).reshape(-1, 4)
    return Matrix(tests, covered, meta[:, 0], meta[:, 1], meta[:, 2], meta[:, 3], files, functions)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--coverage", type=Path, required=True)
    parser.add_argument(
        "--fixtures", type=Path, required=True, help="directory of fixtures-*.jsonl"
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    records = read_test_records(args.fixtures)
    matrix = build_matrix(args.coverage, {t: r["fixtures"] for t, r in records.items()}, args.root)
    durations = np.array([records[t]["seconds"] for t in matrix.tests], dtype=float)
    outcomes = [str(records[t]["outcome"]) for t in matrix.tests]
    passing = np.array([o == "passed" for o in outcomes])

    # Failing and skipped tests neither need covering nor count as covering. Masking leaves
    # their entries stored as zeros, which would count as holders of each arc below.
    covered = sparse.csc_matrix(matrix.covered.multiply(passing[:, None]), dtype=bool)
    covered.eliminate_zeros()
    executed = set(matrix.arc_function[np.diff(covered.indptr) > 0].tolist())
    shared = np.diff(covered.indptr) >= ENVIRONMENT_SHARE * passing.sum()
    covered = sparse.csr_matrix(covered.multiply(~shared[None, :]), dtype=bool)
    covered.eliminate_zeros()
    arc_tests = np.asarray(covered.sum(axis=0)).ravel()
    sizes = np.diff(covered.indptr)

    file_index = {path: i for i, path in enumerate(matrix.files)}
    args.out.mkdir(parents=True, exist_ok=True)
    sparse.save_npz(args.out / "covered.npz", covered)
    np.savez_compressed(
        args.out / "matrix.npz",
        tests=np.array(matrix.tests),
        files=np.array(matrix.files),
        arc_file=matrix.arc_file,
        arc_from=matrix.arc_from,
        arc_to=matrix.arc_to,
        arc_function=matrix.arc_function,
        function_file=np.array([file_index[f.path] for f in matrix.functions]),
        function_name=np.array([f.qualname for f in matrix.functions]),
        function_start=np.array([f.start for f in matrix.functions]),
        function_end=np.array([f.end for f in matrix.functions]),
        durations=durations,
        passing=passing,
    )
    with (args.out / "tests.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["test", "seconds", "outcome", "arcs"])
        for i, nodeid in enumerate(matrix.tests):
            writer.writerow([nodeid, f"{durations[i]:.3f}", outcomes[i], sizes[i]])
    (args.out / "no-coverage.txt").write_text(
        "".join(f"{t}\n" for i, t in enumerate(matrix.tests) if passing[i] and sizes[i] == 0)
    )
    (args.out / "unexecuted.txt").write_text(
        "".join(
            f"{f.path}:{f.start}\t{f.qualname}\t{f.end - f.start + 1} lines\n"
            for i, f in sorted(
                enumerate(matrix.functions), key=lambda pair: (pair[1].path, pair[1].start)
            )
            if i not in executed and ".<locals>." not in f.qualname
        )
    )
    summary = {
        "tests": len(matrix.tests),
        "passing": int(passing.sum()),
        "arcs": int(covered.shape[1]),
        "arcs_covered": int(np.count_nonzero(arc_tests)),
        "environment_arcs": int(shared.sum()),
        "tests_without_measured_coverage": int(np.count_nonzero(passing & (sizes == 0))),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
