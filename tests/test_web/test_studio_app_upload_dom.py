"""Uploading files in Studio (#908) and the upload queue that follows every job
(#1406), driven through the booted shell by ``tests/web_golden/studio_app_upload.mjs``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app_upload.mjs"

CASES = [
    "upload-several-files",
    "upload-keeps-open-reading",
    "same-name-files-keep-their-own-rows",
    "second-batch-joins-running-one",
    "lost-stream-opens-finished-upload",
    "reanalysis-draws-no-second-row",
    "queue-reads-the-stream",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_upload_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
