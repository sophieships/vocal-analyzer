from __future__ import annotations

import ast
import json
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from scipy import sparse

from scripts.test_audit import ablate, mutants, mutation

SOURCE = (
    "import os\n\n\ndef f(a) -> bool:\n    return a > 1\n\n\n@property\ndef g(a):\n    return a\n"
)


def test_stub_mutants_return_constants_that_fit_the_return_annotation() -> None:
    def bodies(source: str) -> list[str]:
        return mutants.stub_bodies(ast.parse(source).body[0])  # type: ignore[arg-type]

    assert [b.splitlines()[1].strip() for b in bodies("def f() -> int | None: ...")] == [
        "return None",
        "return 0",
        "return 1",
    ]
    assert [b.splitlines()[1].strip() for b in bodies("def f() -> 'bool': ...")] == [
        "return None",
        "return True",
        "return False",
    ]
    assert bodies("def f():\n    yield 1\n") == [
        "def {name}(*args, **kwargs):\n    return iter(())\n"
    ]
    assert bodies("async def f() -> int: ...")[0].startswith("async def")


TRAMPOLINED = """
from mutmut.mutation.trampoline import wrap_in_trampoline as _mutmut_mutated, MutantDict
mutants_x_f__mutmut: MutantDict = {}

@_mutmut_mutated(mutants_x_f__mutmut)
def f(a) -> bool:
    return a > 1

def x_f__mutmut_orig(a) -> bool:
    return a > 1

def x_f__mutmut_1(a) -> bool:
    return a >= 1

mutants_x_f__mutmut['_mutmut_orig'] = x_f__mutmut_orig
mutants_x_f__mutmut['x_f__mutmut_1'] = x_f__mutmut_1
"""


def test_stub_mutants_join_the_mutant_dict_of_their_function() -> None:
    code, names = mutants.add_stub_mutants(TRAMPOLINED)
    assert names == ["x_f__mutmut_stub_1", "x_f__mutmut_stub_2", "x_f__mutmut_stub_3"]
    namespace: dict[str, object] = {"MutantDict": dict, "_mutmut_mutated": lambda d: lambda f: f}
    exec(code.replace(TRAMPOLINED.splitlines()[1], ""), namespace)
    stubs = namespace["mutants_x_f__mutmut"]
    assert [stubs[n](5) for n in names] == [None, True, False]  # type: ignore[index]


def test_each_mutant_is_located_at_the_original_line_it_changes(tmp_path: Path) -> None:
    source = tmp_path / "mod.py"
    source.write_text(SOURCE)
    cache = tmp_path / "cache"
    cache.mkdir()
    code, names = mutants.add_stub_mutants(TRAMPOLINED)
    mutants.cache_file(source, SOURCE, cache).write_text(
        json.dumps({"code": code, "mutants": ["x_f__mutmut_1", *names]})
    )

    located = {m["mutant"]: m for m in mutants.locate_mutants(source, cache)}
    assert located["x_f__mutmut_1"]["line"] == 5
    assert located["x_f__mutmut_1"]["kind"] == "mutmut"
    assert located["x_f__mutmut_stub_1"]["kind"] == "stub"
    assert {m["function"] for m in located.values()} == {"f"}


def test_ablation_re_adds_the_cheapest_candidates_that_kill_what_the_kept_tests_miss() -> None:
    killers = {"m1": {"slow", "fast"}, "m2": {"fast", "other"}, "m3": {"other"}, "m4": set()}
    assert ablate.greedy(killers, {"slow": 5.0, "fast": 0.1, "other": 0.1}) == {"fast", "other"}


def test_module_names_follow_the_import_path() -> None:
    name = mutants.module_name("src/vocal_analyzer/engine/pitch.py")
    assert name == "vocal_analyzer.engine.pitch"
    assert mutants.module_name("src/vocal_analyzer/web/__init__.py") == "vocal_analyzer.web"
    assert mutants.module_name("benchmarks/compare.py") == "benchmarks.compare"


def test_sampling_keeps_every_stub_and_at_most_n_mutmut_mutants_per_line() -> None:
    located = [
        {"mutant": f"x_f__mutmut_{n}", "line": 5 if n < 4 else 6, "kind": "mutmut"}
        for n in range(6)
    ]
    located.append({"mutant": "x_f__mutmut_stub_1", "line": 4, "kind": "stub"})
    sampled = mutants.sample_per_line(located, 2)
    lines = [m["line"] for m in sampled if m["kind"] == "mutmut"]
    assert sorted(lines) == [5, 5, 6, 6]
    assert {"mutant": "x_f__mutmut_stub_1", "line": 4, "kind": "stub"} in sampled
    assert mutants.sample_per_line(located, 0) == located


def test_rust_binding_lines_cover_the_bodies_of_functions_that_use_the_binding(
    tmp_path: Path,
) -> None:
    (tmp_path / "m.py").write_text(
        "import vocal_analyzer_core as core\n"  # 1
        "from vocal_analyzer_core import LIVE as L\n"
        "\n"
        "def by_alias():\n"  # 4
        "    return core.run()\n"
        "\n"
        "def by_imported_name():\n"  # 7
        "    return L\n"
        "\n"
        "def by_module_name():\n"  # 10
        "    import vocal_analyzer_core\n"
        "    return vocal_analyzer_core.run()\n"
        "\n"
        "def other():\n"  # 14
        "    return 1\n"
    )
    (tmp_path / "n.py").write_text("def f():\n    return 2\n")
    assert mutants.rust_binding_lines(tmp_path, ["m.py", "n.py"]) == {"m.py": {5, 8, 11, 12}}


def _matrix(directory: Path, runs: dict[str, list[tuple[str, int]]], candidates: list[str]) -> Path:
    """A matrix in which each test runs the (file, line) pairs ``runs`` gives it."""
    tests = list(runs)
    files = sorted({f for lines in runs.values() for f, _ in lines})
    columns = sorted({pair for lines in runs.values() for pair in lines})
    directory.mkdir()
    np.savez(
        directory / "matrix.npz",
        tests=np.array(tests),
        files=np.array(files),
        arc_file=np.array([files.index(f) for f, _ in columns]),
        arc_from=np.array([line for _, line in columns]),
        arc_to=np.full(len(columns), -1),
        passing=np.ones(len(tests), dtype=bool),
    )
    covered = np.array([[pair in runs[t] for pair in columns] for t in tests], dtype=bool)
    sparse.save_npz(directory / "covered.npz", sparse.csc_matrix(covered))
    rows = "".join(f'"{t}",{1.0 if t in candidates else 0.1},,0\n' for t in tests)
    (directory / "tests.csv").write_text("test,seconds,markers,subprocess\n" + rows)
    (directory / "candidates.txt").write_text("".join(f"{t}\n" for t in candidates) + "\n")
    return directory


def _ablate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runs: dict[str, list[tuple[str, int]]],
    candidates: list[str],
    outcomes: dict[tuple[str, str], str | None],
    *args: str,
    sources: dict[str, str] | None = None,
    plans: dict[str, dict[tuple[str, str], str | None]] | None = None,
    hits: dict[str, list[str]] | None = None,
) -> dict[str, str]:
    """Run ablate on ``src/m.py`` (SOURCE) with each run's outcome taken from ``outcomes``.

    ``outcomes[(mutant, test)]`` defaults to "passed"; mutant "*" is any mutant and "" the
    control run; None is no outcome. ``plans[name]`` overrides ``outcomes`` in that plan.
    ``sources`` are more files, which get no mutants; ``hits`` is the collect-only result.
    Returns each candidate's verdict: deletable, needed or the reason it is undecided.
    """
    root, out = tmp_path / "root", tmp_path / "out"
    (out / "mutant-cache").mkdir(parents=True)
    code, stubs = mutants.add_stub_mutants(TRAMPOLINED)
    files = {"src/m.py": (SOURCE, code, ["x_f__mutmut_1", *stubs])}
    files.update({path: (source, source, []) for path, source in (sources or {}).items()})
    for path, (source, mutated, names) in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(source)
        mutants.cache_file(root / path, source, out / "mutant-cache").write_text(
            json.dumps({"code": mutated, "mutants": names})
        )

    def run_plan(name: str, plan: list[dict], *_: object) -> list[dict]:
        table = {**outcomes, **(plans or {}).get(name, {})}
        results = []
        for entry in plan:
            found = []
            for test in entry["tests"]:
                fallback = table.get(("*", test), "passed") if entry["mutant"] else "passed"
                outcome = table.get((entry["mutant"], test), fallback)
                if outcome is not None:
                    found.append({"test": test, "outcome": outcome, "seconds": 0.1})
                if outcome in mutation.FAILURES and entry["mode"] == "first":
                    break
            results.append({**entry, "status": "ok", "outcomes": found})
        return results

    monkeypatch.setattr(ablate, "run_plan", run_plan)
    monkeypatch.setattr(ablate, "collection_hits", lambda *_: hits or {})
    matrix = _matrix(tmp_path / "matrix", runs, candidates)
    ablate.main(["--matrix", str(matrix), "--out", str(out), "--root", str(root), *args])
    verdicts = {t: "deletable" for t in (out / "deletable.txt").read_text().splitlines()}
    for line in (out / "needed.txt").read_text().splitlines():
        verdicts[line.split("\t")[0]] = "needed"
    for line in (out / "undecided.txt").read_text().splitlines():
        test, reason = line.split("\t")
        verdicts[test] = reason
    return verdicts


def test_candidate_ids_with_spaces_in_their_parameters_stay_whole(tmp_path: Path) -> None:
    spaced = "tests/a.py::test_f4[results0-True-F4 4311.0 Hz, off by +180.0 Hz]"
    runs = {spaced: [("src/m.py", 5)], "tests/a.py::test_kept": [("src/m.py", 5)]}
    matrix = _matrix(tmp_path / "matrix", runs, [spaced])
    assert ablate.Audit(matrix, tmp_path, tmp_path).candidates == {spaced}


def test_a_skip_under_a_mutant_kills_it_for_a_candidate_but_not_for_a_kept_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = [("src/m.py", 5)]
    runs = {"t.py::kept": line, "t.py::skips": line, "t.py::quiet": line}
    outcomes: dict[tuple[str, str], str | None] = {
        ("*", "t.py::kept"): "skipped",
        ("*", "t.py::skips"): "xfailed",
    }
    verdicts = _ablate(tmp_path, monkeypatch, runs, ["t.py::skips", "t.py::quiet"], outcomes)
    assert verdicts == {"t.py::skips": "needed", "t.py::quiet": "deletable"}


@pytest.mark.parametrize(
    ("confirm", "strong", "confirmed"),
    [
        ({}, "deletable", 4),
        ({("*", "t.py::kept"): "passed"}, "needed", 0),
        ({("", "t.py::kept"): "failed"}, "needed", 0),
    ],
)
def test_a_kept_test_kills_a_mutant_only_when_its_rerun_and_a_run_without_it_agree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    confirm: dict[tuple[str, str], str | None],
    strong: str,
    confirmed: int,
) -> None:
    line = [("src/m.py", 5)]
    runs = {"t.py::kept": line, "t.py::strong": line}
    outcomes: dict[tuple[str, str], str | None] = {
        ("*", "t.py::kept"): "failed",
        ("*", "t.py::strong"): "failed",
    }
    verdicts = _ablate(
        tmp_path, monkeypatch, runs, ["t.py::strong"], outcomes, plans={"confirm": confirm}
    )
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert verdicts == {"t.py::strong": strong}
    assert (report["kept_kills_confirmed"], report["kept_kills_unconfirmed"]) == (
        confirmed,
        4 - confirmed,
    )


def test_candidates_the_runs_cannot_judge_are_undecided_with_the_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = [("src/m.py", 5)]
    runs = {
        "t.py::kept": line,
        "t.py::kept_skips": line,
        "t.py::skipped": line,
        "t.py::uncollected": line,
        "t.py::silent": line,
        "t.py::strong": line,
        "t.py::weak": line,
        "t.py::rust": [("src/r.py", 5)],
        "t.py::outside": [("src/o.py", 2)],
    }
    outcomes: dict[tuple[str, str], str | None] = {
        ("", "t.py::kept_skips"): "skipped",
        ("*", "t.py::kept_skips"): "failed",
        ("", "t.py::skipped"): "skipped",
        ("", "t.py::uncollected"): None,
        ("*", "t.py::silent"): None,
        ("*", "t.py::strong"): "failed",
    }
    sources = {
        "src/r.py": "import vocal_analyzer_core\n\n\ndef r():\n"
        "    return vocal_analyzer_core.run()\n",
        "src/o.py": "def o():\n    return 1\n",
    }
    candidates = [t for t in runs if not t.startswith("t.py::kept")]
    verdicts = _ablate(
        tmp_path, monkeypatch, runs, candidates, outcomes, "--only", "src/m.py", sources=sources
    )
    assert verdicts == {
        "t.py::skipped": "control run: skipped",
        "t.py::uncollected": "control run: not run",
        "t.py::silent": "no outcome under m.x_f__mutmut_1",
        "t.py::strong": "needed",
        "t.py::weak": "deletable",
        "t.py::rust": "runs the Rust binding",
        "t.py::outside": "runs src/o.py, which is not mutated",
    }


def test_a_candidate_whose_module_or_conftest_runs_a_mutant_at_collection_is_undecided(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tests = [
        "tests/kept.py::kept",
        "tests/a/t.py::below_conftest",
        "tests/ab/t.py::beside_conftest",
        "tests/t.py::own_module",
        "tests/u.py::unmutated_call",
    ]
    runs = {t: [("src/m.py", 5)] for t in tests}
    hits = {"tests/a/conftest.py": ["m.x_f"], "tests/t.py": ["m.x_f"], "tests/u.py": ["m.x_h"]}
    verdicts = _ablate(tmp_path, monkeypatch, runs, tests[1:], {}, hits=hits)
    assert verdicts == {
        "tests/a/t.py::below_conftest": "its module runs src/m.py::f at collection",
        "tests/ab/t.py::beside_conftest": "deletable",
        "tests/t.py::own_module": "its module runs src/m.py::f at collection",
        "tests/u.py::unmutated_call": "deletable",
    }


def test_a_candidate_that_runs_a_function_without_a_mutant_is_undecided(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    f, g, d = ("src/m.py", 5), ("src/m.py", 10), ("src/d.py", 2)
    runs = {
        "t.py::kept": [f, g, d],
        "t.py::unmutated_function": [f, g],
        "t.py::unmutated_file": [f, d],
        "t.py::plain": [f],
    }
    candidates = ["t.py::unmutated_function", "t.py::unmutated_file", "t.py::plain"]
    sources = {"src/d.py": "def d():\n    return 1\n"}
    verdicts = _ablate(tmp_path, monkeypatch, runs, candidates, {}, sources=sources)
    assert verdicts == {
        "t.py::unmutated_function": "runs src/m.py::g, which has no mutant",
        "t.py::unmutated_file": "runs src/d.py::d, which has no mutant",
        "t.py::plain": "deletable",
    }


def test_functions_include_redefinitions_and_definitions_inside_blocks() -> None:
    tree = ast.parse(
        "class C:\n"
        "    @property\n"
        "    def x(self): ...\n"
        "    @x.setter\n"
        "    def x(self, v): ...\n"
        "try:\n"
        "    import fast\n"
        "except ImportError:\n"
        "    def fallback(): ...\n"
        "def outer():\n"
        "    def inner(): ...\n"
    )
    assert [key for key, _ in mutants.functions(tree)] == ["C.x", "C.x", "fallback", "outer"]


UNTOUCHED = (
    '"""Module."""\n'
    "from __future__ import annotations\n"
    "\n"
    "import contextlib\n"
    "\n"
    "\n"
    "class C:\n"
    "    @property\n"
    "    def size(self) -> int:\n"  # 9
    '        """Doc."""\n'
    "        return 5\n"
    "\n"
    "    @contextlib.contextmanager\n"
    "    def opened(self):\n"  # 14
    '        yield "file"\n'
    "\n"
    "    def one(self): return 1\n"
)


def test_a_name_defined_twice_at_one_level_gets_no_stub_guards() -> None:
    source = (
        "import sys\n"
        "\n"
        "if sys.platform:\n"
        "    def score(): return 17\n"
        "else:\n"
        "    def score():\n"
        "        return 23\n"
        "\n"
        "\n"
        "def other():\n"
        "    return 1\n"
    )
    assert mutants.add_stub_mutants(source)[1] == ["x_other__mutmut_stub_1"]


def test_functions_mutmut_left_as_they_are_get_stub_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    active = {"name": ""}
    hits: list[str] = []
    trampoline = types.ModuleType("mutmut.mutation.trampoline")
    trampoline.get_mutant_under_test = lambda: active["name"]  # type: ignore[attr-defined]
    trampoline.record_trampoline_hit = hits.append  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "mutmut.mutation.trampoline", trampoline)
    code, names = mutants.add_stub_mutants(UNTOUCHED)
    assert names == [
        "xǁCǁsize__mutmut_stub_1",
        "xǁCǁsize__mutmut_stub_2",
        "xǁCǁsize__mutmut_stub_3",
        "xǁCǁopened__mutmut_stub_1",
    ]
    namespace: dict[str, object] = {"__name__": "m"}
    exec(code, namespace)
    item = namespace["C"]()  # type: ignore[operator]

    def observe(mutant: str) -> tuple[object, object, object]:
        active["name"] = mutant
        try:
            with item.opened() as opened:
                pass
        except RuntimeError:
            opened = "not entered"
        return item.size, opened, item.one()

    assert observe("") == (5, "file", 1)
    assert observe("m.xǁCǁsize__mutmut_stub_1") == (None, "file", 1)
    assert observe("m.xǁCǁsize__mutmut_stub_3") == (1, "file", 1)
    assert observe("m.xǁCǁopened__mutmut_stub_1") == (5, "not entered", 1)
    assert observe("other.xǁCǁsize__mutmut_stub_3") == (5, "file", 1)
    assert hits == []
    assert observe("stats") == (5, "file", 1)
    assert hits == ["m.xǁCǁopened", "m.xǁCǁsize"]
    assert namespace["C"].size.__doc__ == "Doc."  # type: ignore[attr-defined]


def test_stub_guards_are_located_at_the_function_they_change(tmp_path: Path) -> None:
    source = tmp_path / "mod.py"
    source.write_text(UNTOUCHED)
    (tmp_path / "cache").mkdir()
    code, names = mutants.add_stub_mutants(UNTOUCHED)
    mutants.cache_file(source, UNTOUCHED, tmp_path / "cache").write_text(
        json.dumps({"code": code, "mutants": names})
    )
    located = mutants.locate_mutants(source, tmp_path / "cache")
    assert [(m["mutant"], m["function"], m["kind"], m["line"]) for m in located] == [
        ("xǁCǁsize__mutmut_stub_1", "C.size", "stub", 9),
        ("xǁCǁsize__mutmut_stub_2", "C.size", "stub", 9),
        ("xǁCǁsize__mutmut_stub_3", "C.size", "stub", 9),
        ("xǁCǁopened__mutmut_stub_1", "C.opened", "stub", 14),
    ]
