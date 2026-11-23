"""The stub report run end to end on a toy package, with a stand-in for mutmut's
trampoline, so the tests need no mutmut install."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from scipy import sparse

from scripts.test_audit import mutants, pseudo

REPO = Path(__file__).resolve().parents[2]

TOY = (
    "def checked(a: int) -> int:\n"  # 1
    "    return a + 1\n"
    "\n"
    "\n"
    "def unchecked(a: int) -> int:\n"  # 5
    "    return a * 2\n"
)

TOY_TESTS = """
from toy import checked, unchecked


def test_runs_checked():
    checked(3)


def test_checks_checked():
    assert checked(5) == 6


def test_runs_unchecked():
    unchecked(2)
"""

#: Which toy lines each test runs, and its duration in the matrix (the fastest runs first).
RUNS = {
    "tests/test_toy.py::test_runs_checked": ([2], 0.1),
    "tests/test_toy.py::test_checks_checked": ([2], 0.2),
    "tests/test_toy.py::test_runs_unchecked": ([6], 0.1),
}


@pytest.fixture
def toy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A toy package with its stub mutants cached in ``tmp_path/out``, and its matrix."""
    toy = tmp_path / "toy"
    (toy / "tests").mkdir(parents=True)
    (toy / "pyproject.toml").write_text('[tool.pytest.ini_options]\npythonpath = ["."]\n')
    (toy / "tests/test_toy.py").write_text(TOY_TESTS)
    (toy / "toy.py").write_text(TOY)
    (toy / "mutmut/mutation").mkdir(parents=True)
    (toy / "mutmut/__init__.py").write_text("")
    (toy / "mutmut/mutation/__init__.py").write_text("")
    (toy / "mutmut/mutation/trampoline.py").write_text(
        "import os\n\n\ndef set_mutant_under_test(name):\n"
        '    os.environ["MUTANT_UNDER_TEST"] = name\n\n\n'
        "def get_mutant_under_test():\n"
        '    return os.environ.get("MUTANT_UNDER_TEST", "")\n\n\n'
        "def record_trampoline_hit(name):\n"
        "    pass\n"
    )
    code, names = mutants.add_stub_mutants(TOY)
    cache = tmp_path / "out/mutant-cache"
    cache.mkdir(parents=True)
    mutants.cache_file(toy / "toy.py", TOY, cache).write_text(
        json.dumps({"code": code, "mutants": names})
    )

    matrix = tmp_path / "matrix"
    matrix.mkdir()
    tests = list(RUNS)
    lines = sorted({line for runs, _ in RUNS.values() for line in runs})
    np.savez(
        matrix / "matrix.npz",
        tests=np.array(tests),
        files=np.array(["toy.py"]),
        arc_file=np.zeros(len(lines), dtype=int),
        arc_from=np.array(lines),
        arc_to=np.full(len(lines), -1),
        passing=np.ones(len(tests), dtype=bool),
        durations=np.array([RUNS[t][1] for t in tests]),
    )
    covered = np.array([[line in RUNS[t][0] for line in lines] for t in tests], dtype=bool)
    sparse.save_npz(matrix / "covered.npz", sparse.csc_matrix(covered))
    monkeypatch.setenv("PYTHONPATH", f"{REPO}:{toy}")
    return toy


def report(toy: Path, *args: str) -> list[str]:
    out = toy.parent / "out"
    pseudo.main(
        [
            "--matrix",
            str(toy.parent / "matrix"),
            "--paths",
            "toy.py",
            "--root",
            str(toy),
            "--out",
            str(out),
            "--jobs",
            "2",
            *args,
        ]
    )
    return (out / "pseudo-tested.txt").read_text().splitlines()


def test_a_function_only_tests_without_checks_run_is_pseudo_tested(toy: Path) -> None:
    assert report(toy) == ["toy.py\tunchecked\t3/3 stubs unnoticed"]


def test_a_cap_leaves_the_checking_test_out_when_faster_tests_fill_it(toy: Path) -> None:
    assert report(toy, "--cap", "1") == [
        "toy.py\tchecked\t3/3 stubs unnoticed",
        "toy.py\tunchecked\t3/3 stubs unnoticed",
    ]
