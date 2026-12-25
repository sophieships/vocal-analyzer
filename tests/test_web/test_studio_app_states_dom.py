"""What the Studio shows while it works and when something fails: a followed upload, a
failed job, the open reading's states and the URL a re-analysis leaves, driven through
the booted shell by ``tests/web_golden/studio_app_states.mjs``. The analyzer download question
is in ``test_studio_runtime_consent_dom.py``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app_states.mjs"

CASES = [
    "upload-follows-job-events",
    "job-failure-status",
    "upload-notices-name-the-recording",
    "reading-loads",
    "reading-missing-id",
    "reading-load-fails",
    "reading-without-analysis",
    "rerun-url-follows-the-new-recording",
    "upload-done-races-a-row-press",
    "job-ends-behind-practice",
    "returning-keeps-the-upload",
    "back-opens-the-replacement",
    "older-entry-after-a-reading",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_states_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
