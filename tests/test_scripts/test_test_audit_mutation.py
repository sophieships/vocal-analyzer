from __future__ import annotations

import ast
import json
from pathlib import Path

import numpy as np
from scipy import sparse

from scripts.test_audit import ablate, mutants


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
    source.write_text("import os\n\n\ndef f(a) -> bool:\n    return a > 1\n")
    cache = tmp_path / "cache"
    cache.mkdir()
    code, names = mutants.add_stub_mutants(TRAMPOLINED)
    key = __import__("hashlib").sha256(source.read_bytes()).hexdigest()[:16]
    (cache / f"mod-{key}.json").write_text(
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


def test_rust_binding_lines_cover_the_bodies_of_functions_that_name_the_binding(
    tmp_path: Path,
) -> None:
    (tmp_path / "m.py").write_text(
        "import vocal_analyzer_core\n"  # 1
        "\n"
        "def uses():\n"  # 3
        "    return vocal_analyzer_core.run()\n"
        "\n"
        "def other():\n"  # 6
        "    return 1\n"
    )
    (tmp_path / "n.py").write_text("def f():\n    return 2\n")
    assert mutants.rust_binding_lines(tmp_path, ["m.py", "n.py"]) == {"m.py": {4}}


def _matrix(directory: Path, tests: list[str], candidates: list[str]) -> Path:
    """A matrix directory in which every test covers the one arc 1->2 of ``src/m.py``."""
    directory.mkdir()
    np.savez(
        directory / "matrix.npz",
        tests=np.array(tests),
        files=np.array(["src/m.py"]),
        arc_file=np.array([0]),
        arc_from=np.array([1]),
        arc_to=np.array([2]),
        passing=np.ones(len(tests), dtype=bool),
    )
    sparse.save_npz(directory / "covered.npz", sparse.csc_matrix(np.ones((len(tests), 1), bool)))
    rows = "".join(f'"{t}",0.1,,0\n' for t in tests)
    (directory / "tests.csv").write_text("test,seconds,markers,subprocess\n" + rows)
    (directory / "candidates.txt").write_text("".join(f"{t}\n" for t in candidates) + "\n")
    return directory


def test_candidate_ids_with_spaces_in_their_parameters_stay_whole(tmp_path: Path) -> None:
    spaced = "tests/a.py::test_f4[results0-True-F4 4311.0 Hz, off by +180.0 Hz]"
    matrix = _matrix(tmp_path / "matrix", [spaced, "tests/a.py::test_kept"], [spaced])
    assert ablate.Audit(matrix, tmp_path, tmp_path).candidates == {spaced}
