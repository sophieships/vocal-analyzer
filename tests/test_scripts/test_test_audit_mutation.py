from __future__ import annotations

import ast
import json
import sys
import types
from pathlib import Path

import pytest

from scripts.test_audit import mutants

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


def test_module_names_follow_the_import_path() -> None:
    name = mutants.module_name("src/vocal_analyzer/engine/pitch.py")
    assert name == "vocal_analyzer.engine.pitch"
    assert mutants.module_name("src/vocal_analyzer/web/__init__.py") == "vocal_analyzer.web"
    assert mutants.module_name("benchmarks/compare.py") == "benchmarks.compare"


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
    trampoline = types.ModuleType("mutmut.mutation.trampoline")
    trampoline.get_mutant_under_test = lambda: active["name"]  # type: ignore[attr-defined]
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
