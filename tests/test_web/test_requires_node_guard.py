"""Meta-tests for the requires_node fail-loud guard in conftest.py.

The guard's whole point is a branch that never fires on a healthy machine:
node absent + VOCAL_REQUIRE_GOLDEN=1 must ERROR instead of skip, so a broken
CI node setup cannot silently drop the frontend-logic coverage. Because that
branch is invisible-by-design in normal runs, it gets exercised here via
pytester against the real shipped conftest source (not a copy).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

_GUARD_SOURCE = (Path(__file__).parent / "conftest.py").read_text()

_MARKED_TEST = """
import pytest


@pytest.mark.requires_node
def test_needs_node() -> None:
    pass
"""


def _make_guarded_session(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\nmarkers =\n    requires_node: node-gated frontend JS test\n")
    pytester.makeconftest(_GUARD_SOURCE)
    pytester.makepyfile(_MARKED_TEST)


def test_marked_test_runs_when_node_present(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_guarded_session(pytester)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/node")

    result = pytester.runpytest_inprocess()

    result.assert_outcomes(passed=1)


def test_marked_test_skips_without_node_locally(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_guarded_session(pytester)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.delenv("VOCAL_REQUIRE_GOLDEN", raising=False)

    result = pytester.runpytest_inprocess()

    result.assert_outcomes(skipped=1)


def test_marked_test_fails_loud_without_node_in_ci(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_guarded_session(pytester)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setenv("VOCAL_REQUIRE_GOLDEN", "1")

    result = pytester.runpytest_inprocess()

    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*VOCAL_REQUIRE_GOLDEN=1 but node is required*"])


def test_unmarked_test_is_untouched_by_the_guard(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytester.makeini("[pytest]\nmarkers =\n    requires_node: node-gated frontend JS test\n")
    pytester.makeconftest(_GUARD_SOURCE)
    pytester.makepyfile("def test_plain() -> None:\n    pass\n")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setenv("VOCAL_REQUIRE_GOLDEN", "1")

    result = pytester.runpytest_inprocess()

    result.assert_outcomes(passed=1)
