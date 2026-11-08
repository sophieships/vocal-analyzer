"""The question before the analyzer downloads in the Studio (#1084): an upload, a re-run, a saved
report, a compare and a click on a transcript row's words open the consent sheet, and an upload
after Settings removed the runtime asks again (#1407); Not now and Download and continue, driven
through the booted shell by ``tests/web_golden/studio_runtime_consent.mjs``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_runtime_consent.mjs"

CASES = [
    "runtime-download-asks-first",
    "report-asks-before-runtime-download",
    "compare-asks-before-runtime-download",
    "words-ask-before-runtime-download",
    "reanalyze-declined-leaves-words-editable",
    "asks-again-after-runtime-removed",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_runtime_consent_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
