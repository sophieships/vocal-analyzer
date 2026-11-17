"""Every state of the Recordings library at #recordings (#1082), driven through the booted shell by
``tests/web_golden/studio_library_states.mjs`` with the page clock fixed at 14 Oct 2026."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_library_states.mjs"

CASES = [
    "loading",
    "empty",
    "empty-on-another-host",
    "sample",
    "list-error",
    "rows-and-weeks",
    "routing",
    "search",
    "filter",
    "shared-day-times",
    "upload-rows",
    "failure-out-of-view",
    "offline-delete",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_library_state(case: str) -> None:
    run_studio_case(HARNESS, case)
