"""Rewrite installed callers for the staged move of exercise rules to Rust."""

import argparse
import ast
from itertools import accumulate
from pathlib import Path
from typing import NamedTuple


class Binding(NamedTuple):
    name: str
    call_on_read: bool = False


IMPORTS = {
    "vocal_analyzer.exercises.targets": {
        "derive_exercise_target_profile": Binding("exercise_target_profile"),
    },
    "vocal_analyzer.models.profiles": {
        "BUILTIN_PROFILES": Binding("builtin_goal_profiles", call_on_read=True),
        "get_profile": Binding("profile_for"),
        "validate_profile_key": Binding("validate_goal_profile_key"),
        "resolve_effective_profile": Binding("resolve_goal_profile"),
    },
}
METHODS = {"target_state": "goal_profile_target_state"}
BINDING_MODULE = "vocal_analyzer.models.profiles"


def rewrite(source: str) -> str:
    tree = ast.parse(source)
    encoded = source.encode()
    line_starts = [0, *accumulate(len(line) + 1 for line in encoded.split(b"\n"))]
    edits: list[tuple[int, int, bytes]] = []

    def apply() -> bytes:
        result = encoded
        for start, end, replacement in sorted(edits, reverse=True):
            result = result[:start] + replacement + result[end:]
        return result

    def replace(node: ast.expr | ast.stmt, text: str) -> None:
        assert node.end_lineno is not None and node.end_col_offset is not None
        start = line_starts[node.lineno - 1] + node.col_offset
        end = line_starts[node.end_lineno - 1] + node.end_col_offset
        edits.append((start, end, text.encode()))

    replacements: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or node.level or node.module not in IMPORTS:
            continue
        bindings = IMPORTS[node.module]
        retained = [alias for alias in node.names if alias.name not in bindings]
        migrated = []
        for alias in node.names:
            if alias.name in bindings:
                binding = bindings[alias.name]
                migrated.append(ast.alias(name=binding.name, asname=alias.asname))
                name = alias.asname or binding.name
                suffix = "()" if binding.call_on_read else ""
                replacements[alias.asname or alias.name] = name + suffix
        if migrated:
            indent = " " * node.col_offset
            names = [ast.unparse(alias) for alias in migrated]
            imports = f"from {node.module} import "
            if len(names) == 1:
                imports += names[0]
            else:
                imports += (
                    "(\n" + "".join(f"{indent}    {name},\n" for name in names) + indent + ")"
                )
            if retained:
                remaining = ast.ImportFrom(module=node.module, names=retained, level=0)
                imports += "\n" + indent + ast.unparse(remaining)
            replace(node, imports)

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and node.id in replacements
        ):
            replace(node, replacements[node.id])

    encoded = apply()
    source = encoded.decode()
    line_starts = [0, *accumulate(len(line) + 1 for line in encoded.split(b"\n"))]
    edits.clear()
    tree = ast.parse(source)
    methods = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr in METHODS:
            binding = METHODS[node.func.attr]
            methods.add(binding)
            receiver = ast.get_source_segment(source, node.func.value)
            assert receiver is not None
            replace(node.func, binding)
            first = (node.args or node.keywords)[0]
            start = line_starts[first.lineno - 1] + first.col_offset
            edits.append((start, start, f"{receiver}, ".encode()))

    if methods:
        first_statement = next(
            node
            for node in tree.body
            if not (isinstance(node, ast.ImportFrom) and node.module == "__future__")
            and not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))
        )
        first_line = min(
            [
                first_statement.lineno,
                *(d.lineno for d in getattr(first_statement, "decorator_list", [])),
            ]
        )
        start = line_starts[first_line - 1]
        statement = f"from {BINDING_MODULE} import {', '.join(sorted(methods))}\n"
        edits.append((start, start, statement.encode()))

    return apply().decode()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, metavar="FILE")
    for path in parser.parse_args().paths:
        source = path.read_text()
        rewritten = rewrite(source)
        if rewritten != source:
            path.write_text(rewritten)


if __name__ == "__main__":
    main()
