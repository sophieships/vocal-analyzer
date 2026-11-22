"""Deleting from the Studio library behind the undo bar (#347, #906) and a Practice
take with its record (#1275), driven through the booted shell by
``tests/web_golden/studio_app_delete.mjs``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app_delete.mjs"

CASES = [
    "delete-open-session",
    "delete-errored",
    "delete-only-session",
    "undo-delete-open-session",
    "pagehide-sends-delete",
    "delete-failure-restores-row",
    "delete-practice-take",
    "delete-recording-without-record",
    "deferred-delete-practice-take",
    "refresh-during-delete",
    "refresh-during-delete-wide",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_delete_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
