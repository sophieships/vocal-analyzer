"""The Recordings reading as one state machine (#1401): the open recording, its audio, the
re-analysis it follows and its address agree as the person switches rows, goes Back, compares,
re-analyzes, deletes and uploads, driven through the booted shell by
``tests/web_golden/studio_app_reading.mjs``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app_reading.mjs"

CASES = [
    "keys-behind-compare",
    "previous-audio-detaches",
    "compare-ends-the-rerun-notice",
    "back-before-audio-fails",
    "failed-open-hides-the-previous",
    "one-rerun-per-press",
    "opening-another-stops-following",
    "reanalyze-waits-for-audio",
    "delete-during-rerun",
    "single-upload-url",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_reading_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
