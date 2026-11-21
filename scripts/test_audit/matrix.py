"""Build the tests x branches matrix from a per-test coverage run and rank redundant tests.

Input is a coverage database recorded with :mod:`scripts.test_audit.contexts`, the
plugin's ``fixtures-*.jsonl`` files and pytest's JUnit XML. A test covers the branches
(coverage.py arcs) that ran in its own context plus those of every shared fixture it
used. Only arcs inside function bodies count: module-level code runs once per process at
import, so which test it lands on is an accident of scheduling.

Outputs, in ``--out``:

- ``matrix.npz`` and ``covered.npz``: the tests and the boolean tests x arcs matrix, with
  the arc, file and function tables to look up which tests run a line.
- ``tests.csv``: one row per test: duration, outcome, arcs, arcs no other test covers,
  whether the greedy cover kept it, its nearest neighbor by Jaccard similarity.
- ``candidates.txt``: passing tests the greedy cover left out; removing all of them
  together keeps every covered arc covered.
- ``clusters.txt``: groups of tests whose coverage is identical or nearly so.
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
import heapq
import json
import sqlite3
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import sparse

#: Per-test overhead added to each duration, so the cover does not treat fast tests as free.
TEST_OVERHEAD_SECONDS = 0.05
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


def junit_key(nodeid: str) -> str:
    """The ``classname.name`` JUnit gives a test, from its pytest node id."""
    path, _, rest = nodeid.partition("::")
    module = path.removesuffix(".py").replace("/", ".")
    return f"{module}.{rest.replace('::', '.')}"


def read_junit(path: Path, nodeids: list[str]) -> dict[str, tuple[float, str]]:
    known = {junit_key(nodeid): nodeid for nodeid in nodeids}
    results: dict[str, tuple[float, str]] = {}
    for case in ET.parse(path).iter("testcase"):
        nodeid = known.get(f"{case.get('classname', '')}.{case.get('name', '')}")
        if nodeid is None:
            continue
        outcome = "passed"
        for child in case:
            if child.tag in {"failure", "error"}:
                outcome = "failed"
            elif child.tag == "skipped":
                outcome = "skipped"
        results[nodeid] = (float(case.get("time", 0.0)), outcome)
    return results


def read_test_records(directory: Path) -> dict[str, dict[str, object]]:
    """Each test's shared fixtures, markers and subprocess flag from the plugin's files."""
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


def greedy_cover(covered: sparse.csr_matrix, cost: np.ndarray) -> list[int]:
    """Pick tests until every arc any test covers is covered, best arcs-per-second first."""
    done = np.zeros(covered.shape[1], dtype=bool)
    heap = [
        (-covered.indptr[i + 1] + covered.indptr[i], i)
        for i in range(covered.shape[0])
        if covered.indptr[i + 1] > covered.indptr[i]
    ]
    heap = [(gain / cost[i], i) for gain, i in heap]
    heapq.heapify(heap)
    chosen: list[int] = []
    while heap:
        _, i = heapq.heappop(heap)
        arcs = covered.indices[covered.indptr[i] : covered.indptr[i + 1]]
        gain = int(np.count_nonzero(~done[arcs]))
        if gain == 0:
            continue
        score = -gain / cost[i]
        if heap and score > heap[0][0]:
            heapq.heappush(heap, (score, i))
            continue
        done[arcs] = True
        chosen.append(i)
    return chosen


def jaccard(covered: sparse.csr_matrix) -> np.ndarray:
    """Dense tests x tests Jaccard similarity of covered arcs; a test with no arcs is 0 to all."""
    x = covered.astype(np.float32)
    sizes = np.diff(covered.indptr).astype(np.float32)
    inter = (x @ x.T).toarray()
    union = sizes[:, None] + sizes[None, :] - inter
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(union > 0, inter / union, 0.0)


def nearest(similarity: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Each test's most similar other test and their similarity."""
    others = similarity.copy()
    np.fill_diagonal(others, -1.0)
    best = others.argmax(axis=1)
    return best, others[np.arange(len(best)), best]


def clusters(similarity: np.ndarray, threshold: float) -> list[list[int]]:
    """Group tests linked by similarity at or above ``threshold`` (single linkage)."""
    linked = similarity >= threshold
    np.fill_diagonal(linked, False)
    _, labels = sparse.csgraph.connected_components(sparse.csr_matrix(linked))
    groups: dict[int, list[int]] = defaultdict(list)
    for i, label in enumerate(labels):
        groups[int(label)].append(i)
    return sorted((g for g in groups.values() if len(g) > 1), key=len, reverse=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--coverage", type=Path, required=True)
    parser.add_argument(
        "--fixtures", type=Path, required=True, help="directory of fixtures-*.jsonl"
    )
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cluster-threshold", type=float, default=0.95)
    args = parser.parse_args(argv)

    records = read_test_records(args.fixtures)
    matrix = build_matrix(args.coverage, {t: r["fixtures"] for t, r in records.items()}, args.root)
    results = read_junit(args.junit, matrix.tests)
    durations = np.array([results.get(t, (0.0, "missing"))[0] for t in matrix.tests])
    outcomes = [results.get(t, (0.0, "missing"))[1] for t in matrix.tests]
    passing = np.array([o == "passed" for o in outcomes])

    # Failing and skipped tests neither need covering nor count as covering.
    covered = sparse.csc_matrix(matrix.covered.multiply(passing[:, None]), dtype=bool)
    executed = set(matrix.arc_function[np.diff(covered.indptr) > 0].tolist())
    shared = np.diff(covered.indptr) >= ENVIRONMENT_SHARE * passing.sum()
    covered = sparse.csr_matrix(covered.multiply(~shared[None, :]), dtype=bool)
    covered.eliminate_zeros()
    arc_tests = np.asarray(covered.sum(axis=0)).ravel()
    sizes = np.diff(covered.indptr)
    unique = np.array(
        [
            int(
                np.count_nonzero(
                    arc_tests[covered.indices[covered.indptr[i] : covered.indptr[i + 1]]] == 1
                )
            )
            for i in range(covered.shape[0])
        ]
    )
    chosen = set(greedy_cover(covered, durations + TEST_OVERHEAD_SECONDS))
    similarity_matrix = jaccard(covered)
    best, similarity = nearest(similarity_matrix)
    groups = clusters(similarity_matrix, args.cluster_threshold)
    del similarity_matrix
    cluster_of = {i: n for n, group in enumerate(groups) for i in group}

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
        writer.writerow(
            [
                "test",
                "seconds",
                "outcome",
                "arcs",
                "unique_arcs",
                "in_cover",
                "nearest",
                "jaccard",
                "cluster",
                "markers",
                "subprocess",
            ]
        )
        for i, nodeid in enumerate(matrix.tests):
            writer.writerow(
                [
                    nodeid,
                    f"{durations[i]:.3f}",
                    outcomes[i],
                    sizes[i],
                    unique[i],
                    int(i in chosen),
                    matrix.tests[best[i]] if sizes[i] else "",
                    f"{similarity[i]:.3f}" if sizes[i] else "",
                    cluster_of.get(i, ""),
                    ";".join(records[nodeid].get("markers", [])),  # type: ignore[arg-type]
                    int(bool(records[nodeid].get("subprocess"))),
                ]
            )
    candidates = [
        i for i in range(len(matrix.tests)) if passing[i] and sizes[i] > 0 and i not in chosen
    ]
    (args.out / "candidates.txt").write_text("".join(f"{matrix.tests[i]}\n" for i in candidates))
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
    (args.out / "clusters.txt").write_text(
        "".join(
            f"# cluster {n}: {len(group)} tests\n" + "".join(f"{matrix.tests[i]}\n" for i in group)
            for n, group in enumerate(groups)
        )
    )
    summary = {
        "tests": len(matrix.tests),
        "passing": int(passing.sum()),
        "arcs": int(covered.shape[1]),
        "arcs_covered": int(np.count_nonzero(arc_tests)),
        "environment_arcs": int(shared.sum()),
        "tests_without_measured_coverage": int(np.count_nonzero(passing & (sizes == 0))),
        "tests_with_unique_arcs": int(np.count_nonzero(unique > 0)),
        "greedy_cover_tests": len(chosen),
        "greedy_cover_seconds": round(float(sum(durations[i] for i in chosen)), 1),
        "candidates": len(candidates),
        "candidate_seconds": round(float(durations[candidates].sum()), 1),
        "clusters": len(groups),
        "tests_in_clusters": sum(len(g) for g in groups),
        "cluster_threshold": args.cluster_threshold,
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
