from __future__ import annotations

import csv
import json
from pathlib import Path

import coverage

from scripts.test_audit import matrix


def test_a_line_belongs_to_the_innermost_function_around_it(tmp_path: Path) -> None:
    source = tmp_path / "m.py"
    source.write_text(
        "X = 1\n"  # 1
        "\n"
        "class A:\n"  # 3
        "    @staticmethod\n"
        "    def f():\n"  # 5
        "        def g():\n"
        "            return 1\n"
        "        return g\n"  # 8
    )
    spans = matrix.function_spans(source)
    assert [(f.qualname, f.start, f.end) for f in spans] == [
        ("A.f", 4, 8),
        ("A.f.<locals>.g", 6, 7),
    ]
    owner = matrix.innermost_function_by_line(spans, 8)
    # Decorator and def lines run at import, so they belong to the enclosing scope.
    assert [int(owner[line]) for line in (1, 4, 5, 6, 7, 8)] == [-1, -1, -1, 0, 1, 0]


def test_only_passing_tests_count_toward_the_environment_share(tmp_path: Path) -> None:
    source = tmp_path / "lib.py"
    source.write_text(
        "def unique(flag):\n"  # 1
        "    if flag:\n"
        "        return 1\n"  # 3
        "    return 2\n"
        "\n\n"
        "def common():\n"  # 7
        "    return 1\n"
        "\n\n"
        "def shared_half():\n"  # 11
        "    return 1\n"
        "\n\n"
        "def only_failing():\n"  # 15
        "    return 1\n"
    )
    unique_true, unique_false = [(-1, 2), (2, 3), (3, -1)], [(-1, 2), (2, 4), (4, -1)]
    common, half, failing = [(-7, 8), (8, -7)], [(-11, 12), (12, -11)], [(-15, 16), (16, -15)]
    tests = {
        "t.py::test_fast": (unique_false + common + half, "passed", 0.0),
        "t.py::test_needed": (unique_true + common + half, "passed", 1.0),
        "t.py::test_third": (unique_false + common, "passed", 0.0),
        "t.py::test_fails": (unique_true + common + failing, "failed", 0.0),
        "t.py::test_skipped": (unique_true + common, "skipped", 0.0),
    }
    data = coverage.CoverageData(str(tmp_path / ".coverage"))
    records = []
    for test, (arcs, outcome, seconds) in tests.items():
        data.set_context(f"{test}|run")
        data.add_arcs({str(source): arcs})
        records.append({"test": test, "fixtures": [], "outcome": outcome, "seconds": seconds})
    data.write()
    (tmp_path / "fixtures-main.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    out = tmp_path / "out"
    matrix.main(
        [
            *("--coverage", str(tmp_path / ".coverage"), "--fixtures", str(tmp_path)),
            *("--root", str(tmp_path), "--out", str(out)),
        ]
    )
    # unique(True) has one passing holder, test_needed: two failing holders do not make it
    # an arc nearly every passing test runs. The environment arcs are unique's entry and
    # common(), which all three passing tests run.
    assert json.loads((out / "summary.json").read_text())["environment_arcs"] == 3
    with (out / "tests.csv").open() as handle:
        arcs = {row["test"]: int(row["arcs"]) for row in csv.DictReader(handle)}
    assert arcs == {
        "t.py::test_fast": 4,
        "t.py::test_needed": 4,
        "t.py::test_third": 2,
        "t.py::test_fails": 0,
        "t.py::test_skipped": 0,
    }
    assert (out / "unexecuted.txt").read_text() == "lib.py:15\tonly_failing\t2 lines\n"
