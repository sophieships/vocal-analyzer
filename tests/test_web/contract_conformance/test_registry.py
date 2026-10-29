"""Every golden operation has one explicit owner or one visible pending lane."""

import ast
import json
from collections import Counter
from pathlib import Path

import pytest

from ._harness import operations

PACKAGE = Path(__file__).parent
PENDING = json.loads((PACKAGE / "pending.json").read_text())


def test_registry():
    golden = {f"{op.method.upper()} {op.path}" for op in operations()}
    owners = Counter()
    for file in PACKAGE.glob("test_*.py"):
        for node in ast.parse(file.read_text()).body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "OWNS" for target in node.targets
            ):
                owners.update(f"{method} {path}" for method, path in ast.literal_eval(node.value))
    registered = set(owners) | set(PENDING)
    problems = {
        "missing owner or pending entry": sorted(golden - registered),
        "unknown operation": sorted(registered - golden),
        "duplicate owners": sorted(key for key, count in owners.items() if count != 1),
        "both owned and pending": sorted(set(owners) & set(PENDING)),
    }
    assert not any(problems.values()), json.dumps(problems, indent=2)


@pytest.mark.xfail(strict=True, reason="lanes in flight")
def test_no_operation_is_pending():
    assert not PENDING, f"{len(PENDING)} operations await lanes"


@pytest.mark.parametrize("operation,lane", PENDING.items(), ids=PENDING)
def test_pending_operation(operation, lane):
    pytest.skip(f"pending lane {lane}")
