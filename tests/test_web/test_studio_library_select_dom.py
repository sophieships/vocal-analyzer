"""Select mode and the delete prompts of the Recordings library, and the desktop list opening
its latest recording, driven through the booted shell by
``tests/web_golden/studio_library_select.mjs``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_library_select.mjs"

CASES = [
    "goal-reference",
    "slow-library-reference",
    "older-reference",
    "compare-without-reference",
    "compare-missing-reference",
    "compare-self-reference",
    "desktop-opens-latest",
    "select-mode",
    "select-delete",
    "row-delete",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_library_select(case: str) -> None:
    run_studio_case(HARNESS, case)
