"""Find pseudo-tested functions: functions the suite runs but no test checks.

Each function in ``--paths`` gets stub mutants (:mod:`scripts.test_audit.mutants`: the
whole body returns a constant). Every passing test that runs a line of the function's
body, by the matrix from :mod:`scripts.test_audit.matrix`, can notice a stub. The stubs run
through :mod:`scripts.test_audit.mutation`:

1. ``control``: every involved test once with no mutant active. Only tests that pass
   here are used.
2. ``stub``: each stub against the tests that run its function, fastest first, at most
   ``--cap`` of them, stopping at the first failure, crash or timeout.
3. ``confirm``: each kill again, the stub against that test alone, and that test without a
   mutant. The kill counts only when the first fails and the second passes: state an
   earlier test left, or a timing flake, can fail a test.

``pseudo-tested.txt`` lists each function with a stub no test noticed. A function no
passing test runs gets no stub run; ``unexecuted.txt`` lists those. A function whose
every line runs in at least the matrix's environment share of tests is left out the same
way, since the matrix drops those arcs. Each phase resumes where an interrupted run
stopped.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import sparse

from scripts.test_audit.mutants import function_bodies, locate_mutants, module_name
from scripts.test_audit.mutation import FAILURES, run_plan


def line_tests(matrix_dir: Path) -> tuple[list[str], dict[tuple[str, int], set[int]]]:
    """The matrix's tests, and which of them run each (file, line), from the arcs that
    start or end there."""
    data = np.load(matrix_dir / "matrix.npz")
    files = [str(f) for f in data["files"]]
    covered = sparse.load_npz(matrix_dir / "covered.npz").tocsc()
    by_line: dict[tuple[str, int], set[int]] = defaultdict(set)
    for arc in range(covered.shape[1]):
        holders = covered.indices[covered.indptr[arc] : covered.indptr[arc + 1]].tolist()
        for line in (data["arc_from"][arc], data["arc_to"][arc]):
            if holders and line > 0:
                by_line[(files[int(data["arc_file"][arc])], int(line))].update(holders)
    return [str(t) for t in data["tests"]], by_line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--matrix", type=Path, required=True, help="matrix.py output directory")
    parser.add_argument("--paths", nargs="+", required=True, help="source files to stub")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--cap", type=int, default=0, help="most tests per stub; 0 runs all")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = parser.parse_args(argv)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    tests, by_line = line_tests(args.matrix)
    data = np.load(args.matrix / "matrix.npz")
    passing = data["passing"]
    seconds = dict(zip(tests, data["durations"].tolist(), strict=True))
    cache = out / "mutant-cache"

    # Each stub's function as (file, key), and the passing tests that run it, fastest first.
    # A stub replaces the whole function, so every test that runs a line of it runs the stub.
    where: dict[str, tuple[str, str]] = {}
    runs: dict[str, list[str]] = {}
    for relative in args.paths:
        runners: dict[str, set[int]] = defaultdict(set)
        for key, body in function_bodies(args.root / relative):
            for line in body:
                runners[key] |= by_line.get((relative, line), set())
        for m in locate_mutants(args.root / relative, cache):
            function = str(m["function"])
            ran = [tests[i] for i in runners[function] if passing[i]]
            if m["kind"] == "stub" and ran:
                name = f"{module_name(relative)}.{m['mutant']}"
                where[name] = (relative, function)
                runs[name] = sorted(ran, key=lambda t: (seconds[t], t))
    mutate = out / "mutate.json"
    mutate.write_text(
        json.dumps(
            {
                "modules": {module_name(f): str((args.root / f).resolve()) for f in args.paths},
                "cache": str(cache.resolve()),
            }
        )
    )

    def capped(names: list[str], margin: int = 0) -> list[str]:
        return names[: args.cap + margin] if args.cap else names

    def timeout(names: list[str]) -> float:
        return 30.0 + 5.0 * sum(seconds[t] for t in names)

    # A margin over the cap leaves enough tests when some fail without a mutant.
    involved = sorted(
        {t for ran in runs.values() for t in capped(ran, 5)},
        key=lambda t: (seconds[t], t),
    )
    chunks = [involved[i :: args.jobs * 4] for i in range(args.jobs * 4)]
    control_plan = [
        {"mutant": "", "mode": "all", "tests": c, "timeout": 600 + 10 * len(c)} for c in chunks if c
    ]
    control_ok = {
        o["test"]
        for r in run_plan("control", control_plan, out, mutate, args.jobs, args.root)
        for o in r["outcomes"]
        if o["outcome"] == "passed"
    }
    stub_plan = []
    for name, ran in runs.items():
        chosen = capped([t for t in ran if t in control_ok])
        if chosen:
            stub_plan.append(
                {"mutant": name, "mode": "first", "tests": chosen, "timeout": timeout(chosen)}
            )
    killer = {
        r["mutant"]: next(o["test"] for o in r["outcomes"] if o["outcome"] in FAILURES)
        for r in run_plan("stub", stub_plan, out, mutate, args.jobs, args.root)
        if any(o["outcome"] in FAILURES for o in r["outcomes"])
    }

    def alone(mutant: str, test: str) -> dict[str, object]:
        return {"mutant": mutant, "mode": "all", "tests": [test], "timeout": timeout([test])}

    # The runs without a mutant go last, so state the stub runs leave fails them rather
    # than confirming a kill.
    confirm_plan = [alone(m, t) for m, t in killer.items()]
    confirm_plan += [alone("", t) for t in sorted(set(killer.values()))]
    confirm = {
        (r["mutant"], o["test"]): o["outcome"]
        for r in run_plan("confirm", confirm_plan, out, mutate, args.jobs, args.root)
        for o in r["outcomes"]
    }
    noticed = {
        m
        for m, t in killer.items()
        if confirm.get((m, t)) in FAILURES and confirm.get(("", t)) == "passed"
    }
    counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    run = [str(entry["mutant"]) for entry in stub_plan]
    for name in run:
        counts[where[name]][1] += 1
        counts[where[name]][0] += name not in noticed
    (out / "pseudo-tested.txt").write_text(
        "".join(
            f"{file}\t{function}\t{alive}/{total} stubs unnoticed\n"
            for (file, function), (alive, total) in sorted(counts.items())
            if alive
        )
    )
    report = {
        "paths": args.paths,
        "cap": args.cap,
        "stubs": len(run),
        "noticed": len(noticed),
        "kills_unconfirmed": len(killer) - len(noticed),
        "functions": len(counts),
        "pseudo_tested": sum(1 for alive, _ in counts.values() if alive),
    }
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
