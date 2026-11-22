"""Correcting the reading's words while the reading opens, closes and re-analyzes (#1402), driven
through the booted shell by ``tests/web_golden/studio_reading_edits.mjs``. The rows on their own
are in ``test_studio_transcript_edit_dom.py``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_reading_edits.mjs"

CASES = [
    "open-row-saved-when-the-reading-goes",
    "failed-rerun-leaves-words-editable",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_reading_edits_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
