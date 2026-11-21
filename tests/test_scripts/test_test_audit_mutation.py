from __future__ import annotations

import ast

from scripts.test_audit import mutation


def test_stub_mutants_return_constants_that_fit_the_return_annotation() -> None:
    def bodies(source: str) -> list[str]:
        return mutation.stub_bodies(ast.parse(source).body[0])  # type: ignore[arg-type]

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
    code, names = mutation.add_stub_mutants(TRAMPOLINED)
    assert names == ["x_f__mutmut_stub_1", "x_f__mutmut_stub_2", "x_f__mutmut_stub_3"]
    namespace: dict[str, object] = {"MutantDict": dict, "_mutmut_mutated": lambda d: lambda f: f}
    exec(code.replace(TRAMPOLINED.splitlines()[1], ""), namespace)
    stubs = namespace["mutants_x_f__mutmut"]
    assert [stubs[n](5) for n in names] == [None, True, False]  # type: ignore[index]
