"""Reading, Compare and editing work offline. Uploads and reruns ask for consent."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_runtime_consent.mjs"

CASES = [
    "runtime-download-asks-first",
    "reading-and-compare-offline",
    "words-edit-without-runtime-download",
    "reanalyze-declined-leaves-words-editable",
    "asks-again-after-runtime-removed",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_runtime_consent_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
