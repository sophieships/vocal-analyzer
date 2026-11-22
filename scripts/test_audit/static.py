"""Flag test functions whose assertions check little, from the test source alone.

Signals, per test function in ``tests/``:

- ``no_assert``: no ``assert``, no ``pytest.raises``/``warns``, no ``assert*``/``check*``
  call, and no call to a helper in the same module that asserts. The test passes unless
  the code raises.
- ``mock_only``: every check is on a mock (``assert_called*``, ``call_count``,
  ``call_args``).
- ``weak_only``: every ``assert`` is ``x``, ``not x``, ``x is (not) None``,
  ``isinstance(...)``, ``callable(...)``, ``hasattr(...)`` or ``len(x) > 0``, so almost any
  return value passes.
- ``big_literal``: a string or bytes literal over 2,000 characters (an inline snapshot).

Writes ``static.csv`` (one row per flagged test) and prints counts.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
from collections import Counter
from pathlib import Path

MOCK_ATTRIBUTES = {
    "call_count",
    "call_args",
    "call_args_list",
    "called",
    "mock_calls",
    "await_count",
}
WEAK_CALLS = {"isinstance", "callable", "hasattr"}
BIG_LITERAL = 2000


def _called_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _is_mock_check(node: ast.AST) -> bool:
    if isinstance(node, ast.Call) and _called_name(node).startswith(
        (
            "assert_called",
            "assert_not_called",
            "assert_awaited",
            "assert_any_call",
            "assert_has_calls",
        )
    ):
        return True
    return any(isinstance(n, ast.Attribute) and n.attr in MOCK_ATTRIBUTES for n in ast.walk(node))


def _is_weak(test: ast.expr) -> bool:
    if isinstance(test, (ast.Name, ast.Attribute)):
        return True
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return _is_weak(test.operand)
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        right = test.comparators[0]
        if (
            isinstance(test.ops[0], (ast.Is, ast.IsNot))
            and isinstance(right, ast.Constant)
            and right.value is None
        ):
            return True
        if (
            isinstance(test.left, ast.Call)
            and _called_name(test.left) == "len"
            and isinstance(right, ast.Constant)
            and right.value in (0, 1)
            and isinstance(test.ops[0], (ast.Gt, ast.GtE, ast.NotEq))
        ):
            return True
    return isinstance(test, ast.Call) and _called_name(test) in WEAK_CALLS


def _asserting_helpers(tree: ast.Module) -> set[str]:
    """Module-level functions (not tests) that assert, directly or through each other."""
    helpers = {
        n.name: n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and not n.name.startswith("test")
    }
    asserting = {
        name
        for name, node in helpers.items()
        if any(isinstance(n, ast.Assert) for n in ast.walk(node))
    }
    changed = True
    while changed:
        changed = False
        for name, node in helpers.items():
            if name not in asserting and any(
                isinstance(n, ast.Call) and _called_name(n) in asserting for n in ast.walk(node)
            ):
                asserting.add(name)
                changed = True
    return asserting


def classify(function: ast.FunctionDef | ast.AsyncFunctionDef, helpers: set[str]) -> list[str]:
    asserts = [n for n in ast.walk(function) if isinstance(n, ast.Assert)]
    calls = [n for n in ast.walk(function) if isinstance(n, ast.Call)]
    raises = [c for c in calls if _called_name(c) in {"raises", "warns", "deprecated_call"}]
    checks = [
        c
        for c in calls
        if _called_name(c).startswith(("assert", "check", "expect")) or _called_name(c) in helpers
    ]
    flags = []
    if not asserts and not raises and not checks:
        flags.append("no_assert")
    elif not raises and all(_is_mock_check(n) for n in [*asserts, *checks]):
        flags.append("mock_only")
    elif asserts and not raises and not checks and all(_is_weak(a.test) for a in asserts):
        flags.append("weak_only")
    if any(
        isinstance(n, ast.Constant)
        and isinstance(n.value, (str, bytes))
        and len(n.value) > BIG_LITERAL
        for n in ast.walk(function)
    ):
        flags.append("big_literal")
    return flags


def scan(root: Path) -> list[tuple[str, list[str]]]:
    flagged = []
    for path in sorted(root.glob("tests/**/test_*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        helpers = _asserting_helpers(tree)
        relative = path.relative_to(root).as_posix()
        for node in tree.body:
            members = [(None, node)]
            if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                members = [(node.name, child) for child in node.body]
            for owner, member in members:
                if isinstance(
                    member, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and member.name.startswith("test"):
                    flags = classify(member, helpers)
                    if flags:
                        name = f"{owner}::{member.name}" if owner else member.name
                        flagged.append((f"{relative}::{name}", flags))
    return flagged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    flagged = scan(args.root)
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "static.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["test", "flags"])
        writer.writerows((test, ";".join(flags)) for test, flags in flagged)
    counts = Counter(flag for _, flags in flagged for flag in flags)
    print(json.dumps(dict(sorted(counts.items())), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
