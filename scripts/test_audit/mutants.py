"""Generate mutants and find the original line and function each one changes.

mutmut generates the mutants: each function becomes a trampoline that calls the
original or one mutated copy, picked at call time. Next to mutmut's mutants this adds
*stub* mutants, whose whole body returns a constant (extreme mutation): a function whose
stubs no test notices is executed by the suite but not checked by it. A function mutmut
leaves as it is (decorated, with a non-literal default, or with nothing to mutate) gets
its stubs as guards at the top of its body that return while that stub is active, unless
its name is defined more than once at one level, since the guards cannot tell those apart.
Like mutmut's trampolines, the guards report each call while the mutant ``stats`` is active.
"""

from __future__ import annotations

import ast
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

RUST_BINDING = "vocal_analyzer_core"
STUB_PREFIX = "_stub_"
#: Changes with the generated code, so a cache that older code wrote is not reused.
GENERATOR = "3"

#: Constants a stub returns, by the outer name of the function's return annotation.
STUB_VALUES = {
    "bool": ["True", "False"],
    "int": ["0", "1"],
    "float": ["0.0", "1.0"],
    "str": ["''", "'A'"],
    "list": ["[]"],
    "Sequence": ["[]"],
    "Iterable": ["[]"],
    "dict": ["{}"],
    "Mapping": ["{}"],
    "tuple": ["()"],
    "set": ["set()"],
    "frozenset": ["frozenset()"],
}


def _annotation_names(node: ast.expr | None) -> list[str]:
    """Outer names in a return annotation: ``int | None`` gives ``["int", "None"]``."""
    if node is None:
        return []
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _annotation_names(node.left) + _annotation_names(node.right)
    if isinstance(node, ast.Constant):
        if node.value is None:
            return ["None"]
        if isinstance(node.value, str):
            try:
                return _annotation_names(ast.parse(node.value, mode="eval").body)
            except SyntaxError:
                return []
    if isinstance(node, ast.Subscript):
        return _annotation_names(node.value)
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, ast.Name):
        return [node.id]
    return []


def _generator(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(function))


def _stub_values(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    values = ["None"]
    for name in _annotation_names(function.returns):
        values.extend(v for v in STUB_VALUES.get(name, []) if v not in values)
    return values


def stub_bodies(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Return the stub definitions (without names) to try for one function."""
    generator = _generator(function)
    if isinstance(function, ast.AsyncFunctionDef):
        return (
            ["async def {name}(*args, **kwargs):\n    return\n    yield\n"]
            if generator
            else ["async def {name}(*args, **kwargs):\n    return None\n"]
        )
    if generator:
        return ["def {name}(*args, **kwargs):\n    return iter(())\n"]
    return [f"def {{name}}(*args, **kwargs):\n    return {v}\n" for v in _stub_values(function)]


def _docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _add_stub_guards(code: str, tree: ast.Module, taken: dict[str, int]) -> tuple[str, list[str]]:
    """Stub guards for every function mutmut left as it is; ``taken`` counts used stubs."""
    lines = (code.rstrip("\n") + "\n").splitlines(keepends=True)
    inserts: list[tuple[int, str]] = []
    names = []
    defined = Counter(key for key, node in functions(tree) if "__mutmut_" not in node.name)
    for key, node in functions(tree):
        trampolined = any(
            getattr(getattr(d, "func", None), "id", "") == "_mutmut_mutated"
            for d in node.decorator_list
        )
        first = node.body[0]
        indent = lines[first.lineno - 1][: first.col_offset]
        if "__mutmut_" in node.name or trampolined or indent.strip() or defined[key] > 1:
            continue  # generated, trampolined, a body on the ``def`` line, or a reused name
        cls, _, name = key.rpartition(".")
        prefix = f"xǁ{cls}ǁ{name}__mutmut" if cls else f"x_{name}__mutmut"
        plain = not _generator(node) and isinstance(node, ast.FunctionDef)
        mangled = "." + prefix.removesuffix("__mutmut")
        guards = [
            f"{indent}if _mutmut_active() == 'stats':\n"
            f"{indent}    _mutmut_hit(__name__ + {mangled!r})\n"
        ]
        for value in _stub_values(node) if plain else [""]:
            taken[prefix] = taken.get(prefix, 0) + 1
            names.append(f"{prefix}{STUB_PREFIX}{taken[prefix]}")
            check = f"_mutmut_active() == __name__ + {'.' + names[-1]!r}"
            guards.append(f"{indent}if {check}:\n{indent}    {f'return {value}'.strip()}\n")
        at = first.end_lineno if _docstring(first) else first.lineno - 1
        inserts.append((at or 0, "".join(guards)))
    if not inserts:
        return code, []
    for at, text in sorted(inserts, reverse=True):
        lines.insert(at, text)
    head = 0
    for statement in tree.body:
        future = isinstance(statement, ast.ImportFrom) and statement.module == "__future__"
        if not (future or (head == 0 and _docstring(statement))):
            break
        head = statement.end_lineno or 0
    lines.insert(
        head,
        "from mutmut.mutation.trampoline import get_mutant_under_test as _mutmut_active, "
        "record_trampoline_hit as _mutmut_hit\n",
    )
    return "".join(lines), names


def add_stub_mutants(code: str) -> tuple[str, list[str]]:
    """Add stub mutants to mutmut's output: in the mutant dict of every trampolined function,
    and as guards at the top of every function mutmut left as it is (see the module doc)."""
    tree = ast.parse(code)
    origs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    classmethods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.endswith("__mutmut_orig"):
                origs[node.name.removesuffix("_orig")] = node
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and getattr(decorator.func, "id", "") == "_mutmut_mutated"
                    and any(k.arg == "is_classmethod" for k in decorator.keywords)
                ):
                    classmethods.add(node.name)
    lines: list[str] = []
    names = []
    taken: dict[str, int] = {}
    for prefix, orig in origs.items():
        if prefix.rpartition("ǁ")[2].removesuffix("__mutmut") in classmethods:
            continue  # the trampoline looks classmethod mutants up on the class
        for n, body in enumerate(stub_bodies(orig), start=1):
            name = f"{prefix}{STUB_PREFIX}{n}"
            lines.append(body.replace("{name}", name))
            lines.append(f"mutants_{prefix}[{name!r}] = {name}\n")
            names.append(name)
            taken[prefix] = n
    guarded, guards = _add_stub_guards(code, tree, taken)
    return "\n".join([guarded.rstrip("\n"), "", *lines]), [*names, *guards]


def cache_file(path: Path, code: str, cache: Path) -> Path:
    """Where :func:`mutated_source` keeps the mutants of ``path`` whose source is ``code``."""
    key = hashlib.sha256(f"{GENERATOR}\n{code}".encode()).hexdigest()[:16]
    return cache / f"{path.stem}-{key}.json"


def mutated_source(path: Path, cache: Path) -> tuple[str, list[str]]:
    """Return mutmut's trampolined source for ``path`` plus stubs, and the mutant names."""
    code = path.read_text()
    cached = cache_file(path, code, cache)
    if cached.exists():
        data = json.loads(cached.read_text())
        return data["code"], data["mutants"]
    import mutmut.configuration
    from mutmut.mutation.file_mutation import mutate_file_contents

    if mutmut.configuration._config is None:
        mutmut.configuration._config = type("Config", (), {"do_not_mutate_patterns": []})()
    mutated = mutate_file_contents(str(path), code)
    source, stubs = add_stub_mutants(mutated.code if mutated.mutant_names else code)
    names = [*mutated.mutant_names, *stubs]
    cache.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps({"code": source, "mutants": names}))
    return source, names


def module_name(relative: str) -> str:
    """``src/vocal_analyzer/a/b.py`` is ``vocal_analyzer.a.b``; packages drop ``__init__``."""
    parts = Path(relative.removeprefix("src/")).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def functions(
    tree: ast.AST, owner: str = ""
) -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Functions not nested in another, by name or ``Class.method`` as mutmut mangles them.

    Redefinitions are all yielded (a property's getter and setter share a key), and so are
    functions inside module- or class-level blocks such as ``if``, which mutmut skips.
    """
    for child in ast.iter_child_nodes(tree):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield (f"{owner}.{child.name}" if owner else child.name), child
        elif isinstance(child, ast.ClassDef):
            yield from functions(child, child.name)
        elif not isinstance(child, ast.expr):
            yield from functions(child, owner)


def function_bodies(path: Path) -> list[tuple[str, range]]:
    """Each of :func:`functions`' keys with the body lines of that definition."""
    return [
        (key, range(node.body[0].lineno, (node.end_lineno or 0) + 1))
        for key, node in functions(ast.parse(path.read_text()))
    ]


def _function_nodes(tree: ast.AST) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    found: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    for key, node in functions(tree):
        found.setdefault(key, node)
    return found


def _start(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    return min([node.lineno, *(d.lineno for d in node.decorator_list)])


def _statement_line(function: ast.AST, line: int) -> int:
    """The first line of the innermost statement holding ``line`` (coverage reports those)."""
    starts = [
        node.lineno
        for node in ast.walk(function)
        if isinstance(node, ast.stmt) and node.lineno <= line <= (node.end_lineno or node.lineno)
    ]
    return max([getattr(function, "lineno", line), *starts])


def _original_key(mangled: str) -> str:
    """``x_f`` is ``f``; ``xǁCǁm`` is ``C.m``."""
    if mangled.startswith("xǁ"):
        _, cls, method = mangled.split("ǁ", 2)
        return f"{cls}.{method}"
    return mangled.removeprefix("x_")


def locate_mutants(path: Path, cache: Path) -> list[dict[str, object]]:
    """Name every mutant of one file with the original line and function it changes."""
    source, names = mutated_source(path, cache)
    if not names:
        return []
    generated = _function_nodes(ast.parse(source))
    lines = source.splitlines()
    original_tree = ast.parse(path.read_text())
    originals = _function_nodes(original_tree)

    def body(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
        return lines[_start(node) - 1 : node.end_lineno][1:]

    located = []
    for name in names:
        mangled, _, rest = name.partition("__mutmut_")
        key = _original_key(mangled)
        cls = key.rpartition(".")[0]
        original = originals.get(key)
        if original is None:
            continue
        if rest.startswith(STUB_PREFIX.strip("_")):
            line, kind = original.lineno, "stub"
        else:
            orig = generated.get(
                f"{cls}.{mangled}__mutmut_orig" if cls else f"{mangled}__mutmut_orig"
            )
            mutant = generated.get(f"{cls}.{name}" if cls else name)
            if orig is None or mutant is None:
                continue
            offset = next(
                (
                    i
                    for i, (a, b) in enumerate(zip(body(orig), body(mutant), strict=False))
                    if a != b
                ),
                0,
            )
            line = _statement_line(original, _start(original) + 1 + offset)
            kind = "mutmut"
        located.append(
            {
                "mutant": name,
                "line": line,
                "function": key,
                "kind": kind,
                "function_start": original.lineno,
            }
        )
    return located


def rust_binding_lines(root: Path, files: list[str]) -> dict[str, set[int]]:
    """Body lines of every function that uses the Rust binding module, by file.

    A function uses it when it names the module or a name an import binds from it: an
    alias (``import vocal_analyzer_core as core``) or an imported name.
    """
    found: dict[str, set[int]] = defaultdict(set)
    for relative in files:
        source = (root / relative).read_text()
        if RUST_BINDING not in source:
            continue
        tree = ast.parse(source)
        names = {RUST_BINDING}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(
                    a.asname or RUST_BINDING
                    for a in node.names
                    if a.name.partition(".")[0] == RUST_BINDING
                )
            elif (
                isinstance(node, ast.ImportFrom)
                and (node.module or "").partition(".")[0] == RUST_BINDING
            ):
                names.update(a.asname or a.name for a in node.names)
        for _, function in functions(tree):
            used = {n.id for n in ast.walk(function) if isinstance(n, ast.Name)}
            if used & names or RUST_BINDING in ast.unparse(function):
                found[relative].update(
                    range(function.body[0].lineno, (function.end_lineno or 0) + 1)
                )
    return found


def sample_per_line(located: list[dict[str, object]], per_line: int) -> list[dict[str, object]]:
    """Keep every stub mutant and ``per_line`` mutmut mutants per line, chosen by name hash."""
    if per_line <= 0:
        return located
    by_line: dict[object, list[dict[str, object]]] = defaultdict(list)
    for m in located:
        if m["kind"] == "mutmut":
            by_line[m["line"]].append(m)
    chosen = {
        id(m)
        for group in by_line.values()
        for m in sorted(group, key=lambda m: hashlib.sha1(str(m["mutant"]).encode()).hexdigest())[
            :per_line
        ]
    }
    return [m for m in located if m["kind"] == "stub" or id(m) in chosen]
