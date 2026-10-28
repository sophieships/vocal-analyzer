"""What the Studio shows while it works and when something fails (#1082): a followed upload, a
failed job, the open reading's states and the runtime question, driven through the booted shell
by ``tests/web_golden/studio_app_states.mjs``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app_states.mjs"

CASES = [
    "upload-follows-job-events",
    "job-failure-status",
    "runtime-download-asks-first",
    "report-asks-before-runtime-download",
    "compare-asks-before-runtime-download",
    "reading-loads",
    "reading-missing-id",
    "reading-load-fails",
    "delete-open-reading",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_states_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
