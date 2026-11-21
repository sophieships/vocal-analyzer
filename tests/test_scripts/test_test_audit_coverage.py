from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
from scipy import sparse

from scripts.test_audit import matrix, static


def _rows(*tests: list[int], arcs: int) -> sparse.csr_matrix:
    dense = np.zeros((len(tests), arcs), dtype=bool)
    for i, covered in enumerate(tests):
        dense[i, covered] = True
    return sparse.csr_matrix(dense)


def test_the_greedy_cover_drops_a_test_whose_arcs_two_cheaper_tests_cover() -> None:
    covered = _rows([0, 1, 2, 3], [0, 1], [2, 3], [3], arcs=4)
    # The broad test is slow; the two halves together cost less and cover the same arcs.
    chosen = matrix.greedy_cover(covered, np.array([10.0, 1.0, 1.0, 1.0]))
    assert sorted(chosen) == [1, 2]


def test_the_greedy_cover_keeps_the_only_test_of_an_arc() -> None:
    covered = _rows([0, 1], [0, 1], [2], arcs=3)
    assert sorted(matrix.greedy_cover(covered, np.ones(3))) == [0, 2]


def test_tests_with_identical_coverage_form_one_cluster() -> None:
    covered = _rows([0, 1, 2], [0, 1, 2], [5, 6], [0, 1, 2, 3], arcs=7)
    groups = matrix.clusters(matrix.jaccard(covered), threshold=0.95)
    assert groups == [[0, 1]]
    best, similarity = matrix.nearest(matrix.jaccard(covered))
    assert best[0] == 1 and similarity[0] == 1.0
    assert best[3] in (0, 1) and similarity[3] == 0.75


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


def test_junit_cases_map_to_node_ids_for_functions_and_class_methods() -> None:
    assert (
        matrix.junit_key("tests/test_x/test_y.py::test_a[1-b]") == "tests.test_x.test_y.test_a[1-b]"
    )
    assert matrix.junit_key("tests/test_y.py::TestK::test_b") == "tests.test_y.TestK.test_b"


def _classify(source: str) -> list[str]:
    tree = ast.parse(source)
    return static.classify(tree.body[-1], static._asserting_helpers(tree))


def test_static_signals_tell_weak_and_missing_checks_from_real_ones() -> None:
    assert _classify("def test_a():\n    run()\n") == ["no_assert"]
    assert _classify("def test_a():\n    assert run() is not None\n") == ["weak_only"]
    assert _classify("def test_a():\n    m.assert_called_once()\n") == ["mock_only"]
    assert _classify("def test_a():\n    assert run() == 3\n") == []
    assert _classify("def test_a():\n    with pytest.raises(E):\n        run()\n") == []
    helper = "def check(x):\n    assert x == 1\n\ndef wrap(x):\n    check(x)\n\n"
    assert _classify(helper + "def test_a():\n    wrap(run())\n") == []
