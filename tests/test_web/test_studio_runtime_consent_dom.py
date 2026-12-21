"""Reading, Compare and editing work offline. Uploads and reruns need no download."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_runtime_consent.mjs"

CASES = [
    "upload-offline",
    "rerun-offline",
    "reading-and-compare-offline",
    "words-edit-without-runtime-download",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_runtime_consent_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
