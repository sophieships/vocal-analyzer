"""Retrying a failed analysis from the Recordings list, driven through the
booted shell by ``tests/web_golden/studio_app_retry.mjs``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app_retry.mjs"

CASES = [
    "retry-then-fail-again",
    "retry-then-done",
    "retry-benign-conflicts",
    "retry-failures",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_retry_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
