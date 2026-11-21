"""The mutation plugin run end to end on a toy package, with a stand-in for mutmut's
trampoline, so the tests need no mutmut install."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from scripts.test_audit import mutants, mutation

REPO = Path(__file__).resolve().parents[2]
MUTANT = "toy.x_f__mutmut_1"

TOY_TESTS = """
import os
import time
from pathlib import Path

import pytest

from toy import f

DATA = Path(os.environ["VOCAL_ANALYZER_DATA_DIR"])  # bound once, in the plan's process


def test_hang():
    if f() != 1:
        time.sleep(60)


def test_slow():
    if f() != 1:
        time.sleep(1)


def test_crash():
    if f() != 1:
        os._exit(7)


def test_exit():
    if f() != 1:
        os._exit(0)


def test_check():
    assert f() == 1


def test_skip():
    if f() != 1:
        pytest.skip("changed")


def test_xfail():
    if f() != 1:
        pytest.xfail("changed")


@pytest.mark.xfail(strict=False)
def test_marked():
    assert f() == 1


def test_fresh_dirs():
    for name in ("HOME", "XDG_CACHE_HOME", "VOCAL_ANALYZER_DATA_DIR"):
        marker = Path(os.environ[name]) / "marker"
        assert not marker.exists()
        marker.write_text("x")


def test_collection_dir():
    marker = DATA / "collection-marker"
    assert not marker.exists()
    marker.write_text("x")
"""

Run = Callable[..., list[dict[str, object]]]


def entry(mutant: str, tests: list[str], mode: str = "all", timeout: float = 60) -> dict:
    return {
        "mutant": mutant,
        "mode": mode,
        "tests": [f"tests/test_toy.py::{t}" for t in tests],
        "timeout": timeout,
    }


@pytest.fixture
def toy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A toy package whose one mutant makes ``f()`` return 2; ``tmp_path/mutate.json``
    names it."""
    toy = tmp_path / "toy"
    (toy / "tests").mkdir(parents=True)
    (toy / "pyproject.toml").write_text('[tool.pytest.ini_options]\npythonpath = ["."]\n')
    (toy / "tests/test_toy.py").write_text(TOY_TESTS)
    source = toy / "toy.py"
    source.write_text("def f():\n    return 1\n")
    (toy / "mutmut/mutation").mkdir(parents=True)
    (toy / "mutmut/__init__.py").write_text("")
    (toy / "mutmut/mutation/__init__.py").write_text("")
    (toy / "mutmut/mutation/trampoline.py").write_text(
        "import os\n\n\ndef set_mutant_under_test(name):\n"
        '    os.environ["MUTANT_UNDER_TEST"] = name\n'
    )
    cache = tmp_path / "cache"
    cache.mkdir()
    mutated = (
        "import os\n\nfrom mutmut.mutation import trampoline\n\n\ndef f():\n"
        '    if os.environ.get("MUTANT_UNDER_TEST") == "stats":\n'
        '        trampoline.record_trampoline_hit("toy.x_f")\n'
        f'    return 2 if os.environ.get("MUTANT_UNDER_TEST") == "{MUTANT}" else 1\n'
    )
    mutants.cache_file(source, source.read_text(), cache).write_text(
        json.dumps({"code": mutated, "mutants": ["x_f__mutmut_1"]})
    )
    mutate = tmp_path / "mutate.json"
    mutate.write_text(json.dumps({"modules": {"toy": str(source)}, "cache": str(cache)}))
    monkeypatch.setenv("PYTHONPATH", f"{REPO}:{toy}")
    return toy


@pytest.fixture
def run(toy: Path, tmp_path: Path) -> Run:
    """Run a plan on the toy package."""

    def run(plan: list[dict], name: str = "plan", jobs: int = 2) -> list[dict[str, object]]:
        return mutation.run_plan(name, plan, tmp_path, tmp_path / "mutate.json", jobs, toy)

    return run


def test_mutants_that_cannot_take_effect_stop_the_run(
    run: Run, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(subprocess.CalledProcessError):
        run([entry("toy.x_f__mutmut_9", ["test_check"])])
    assert "unknown mutants: toy.x_f__mutmut_9" in capfd.readouterr().err

    monkeypatch.setenv("PYTEST_ADDOPTS", "-p toy")
    with pytest.raises(subprocess.CalledProcessError):
        run([entry(MUTANT, ["test_check"])])
    assert "toy was imported before the mutation finder was installed" in capfd.readouterr().err


def test_each_mutant_child_starts_with_empty_home_and_data_directories(run: Run) -> None:
    plan = [entry(MUTANT, ["test_fresh_dirs"]), entry("", ["test_fresh_dirs"])]
    results = run(plan, jobs=1)
    assert [o["outcome"] for r in results for o in r["outcomes"]] == ["passed", "passed"]


def test_each_plan_starts_with_an_empty_run_directory(run: Run) -> None:
    first = run([entry("", ["test_collection_dir"])], name="first")
    second = run([entry("", ["test_collection_dir"])], name="second")
    assert [o["outcome"] for r in first + second for o in r["outcomes"]] == ["passed", "passed"]


def test_a_rerun_reuses_only_results_whose_whole_plan_entry_is_unchanged(
    run: Run, tmp_path: Path
) -> None:
    unchanged = entry(MUTANT, ["test_check"])
    run([unchanged])
    results = run([entry(MUTANT, ["test_check", "test_marked"]), unchanged])
    assert sorted(len(r["outcomes"]) for r in results) == [1, 2]  # type: ignore[arg-type]
    assert len((tmp_path / "plan.results.jsonl").read_text().splitlines()) == 2


def test_a_stored_timeout_is_reused_only_under_a_deadline_no_longer_than_its_own(
    run: Run, tmp_path: Path
) -> None:
    slow = entry(MUTANT, ["test_slow"], timeout=0.5)
    test = slow["tests"][0]
    results = tmp_path / "plan.results.jsonl"
    legacy = {"mutant": MUTANT, "mode": "all", "tests": [test], "status": "timeout"}
    timed_out = [{"test": test, "outcome": "timeout"}]
    results.write_text(json.dumps({**legacy, "outcomes": timed_out}) + "\n")  # stores no timeout

    def outcomes(plan_entry: dict) -> list[object]:
        return [o["outcome"] for r in run([plan_entry]) for o in r["outcomes"]]  # type: ignore[attr-defined]

    assert outcomes(slow) == ["timeout"]
    assert outcomes(slow) == ["timeout"]
    assert len(results.read_text().splitlines()) == 2
    assert outcomes({**slow, "timeout": 30}) == ["passed"]


def test_a_crash_or_timeout_counts_against_the_test_that_was_running(run: Run) -> None:
    results = run(
        [
            entry(MUTANT, ["test_missing", "test_hang"], timeout=0.5),
            entry(MUTANT, ["test_crash", "test_check"]),
        ]
    )
    outcomes = {o["test"].split("::")[1]: o["outcome"] for r in results for o in r["outcomes"]}
    assert outcomes == {"test_hang": "timeout", "test_crash": "crashed", "test_check": "failed"}


def test_a_test_that_ends_the_child_with_status_0_kills_nothing(run: Run) -> None:
    results = run([entry(MUTANT, ["test_exit", "test_check"], mode="first")])
    outcomes = {o["test"].split("::")[1]: o["outcome"] for r in results for o in r["outcomes"]}
    assert outcomes == {"test_exit": "exited", "test_check": "failed"}


def test_a_skip_or_xfail_under_a_mutant_is_reported_as_such(run: Run) -> None:
    plan = [entry(MUTANT, ["test_skip", "test_xfail", "test_marked"]), entry("", ["test_marked"])]
    outcomes = {
        (r["mutant"], o["test"].split("::")[1]): o["outcome"]
        for r in run(plan)
        for o in r["outcomes"]  # type: ignore[attr-defined]
    }
    assert outcomes == {
        (MUTANT, "test_skip"): "skipped",
        (MUTANT, "test_xfail"): "xfailed",
        (MUTANT, "test_marked"): "xfailed",
        ("", "test_marked"): "passed",
    }


def test_collection_notes_the_mutated_functions_each_test_file_and_conftest_ran(
    toy: Path, tmp_path: Path
) -> None:
    (toy / "tests/test_snapshot.py").write_text(
        "from toy import f\n\nSNAPSHOT = f()\n\n\ndef test_snapshot():\n    assert SNAPSHOT == 1\n"
    )
    (toy / "tests/deep").mkdir()
    (toy / "tests/deep/conftest.py").write_text(
        "from toy import f\n\nf()\n\n\ndef pytest_collection_modifyitems(items):\n    f()\n"
    )
    (toy / "tests/deep/test_deep.py").write_text("def test_deep():\n    pass\n")
    files = ["tests/test_toy.py", "tests/test_snapshot.py", "tests/deep/test_deep.py"]
    hits = mutation.collection_hits(files, tmp_path, tmp_path / "mutate.json", toy)
    assert hits == {
        "tests/test_snapshot.py": ["toy.x_f"],
        "tests/deep/conftest.py": ["toy.x_f"],
        "": ["toy.x_f"],
    }


def test_collection_leaves_out_calls_a_library_module_makes_in_its_own_body_on_import(
    toy: Path, tmp_path: Path
) -> None:
    (toy / "lib.py").write_text("from toy import f\n\nVALUE = f()\n")
    (toy / "tests/test_lib.py").write_text(
        "from lib import VALUE\n\n\ndef test_lib():\n    assert VALUE == 1\n"
    )
    (toy / "tests/helper.py").write_text("from toy import f\n\nHELPER = f()\n")
    (toy / "tests/test_helper.py").write_text(
        "from helper import HELPER\n\n\ndef test_helper():\n    assert HELPER == 1\n"
    )
    (toy / "tests/test_snapshot.py").write_text(
        "from toy import f\n\nSNAPSHOT = f()\n\n\ndef test_snapshot():\n    assert SNAPSHOT == 1\n"
    )
    files = ["tests/test_lib.py", "tests/test_helper.py", "tests/test_snapshot.py"]
    hits = mutation.collection_hits(files, tmp_path, tmp_path / "mutate.json", toy)
    assert hits == {"tests/test_helper.py": ["toy.x_f"], "tests/test_snapshot.py": ["toy.x_f"]}
