"""Shared fail-loud node guard for the frontend JS tests.

Most tests in this package shell out to a ``node`` runtime to exercise the
vanilla-JS logic modules. Locally they should skip cleanly when a contributor
has no node installed; in CI a missing node must fail loudly instead of
silently vanishing (a broken node setup would otherwise leave most
frontend-logic coverage green-but-absent).

Mark such a test with ``@pytest.mark.requires_node``. The hook below turns the
marker into a skip locally and an error when ``VOCAL_REQUIRE_GOLDEN=1`` (which
the CI workflow always sets). This mirrors the node-presence half of the
inline ``_require_runtime`` guards the jsdom DOM-golden tests keep (those
also check for their jsdom node_modules), centralized so every
``requires_node``-marked test gets the same fail-loud behavior.
"""

from __future__ import annotations

import os
import shutil

import pytest

_NODE_REASON = "node is required for the frontend JS tests"


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("requires_node") is None:
        return
    if shutil.which("node") is not None:
        return
    if os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1":
        pytest.fail(
            f"VOCAL_REQUIRE_GOLDEN=1 but {_NODE_REASON}. "
            "CI must install node before invoking pytest — a silent skip here "
            "would drop the frontend-logic coverage while CI stayed green.",
            pytrace=False,
        )
    pytest.skip(_NODE_REASON)
