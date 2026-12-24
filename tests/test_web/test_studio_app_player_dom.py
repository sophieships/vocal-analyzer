"""The reading's Player following its audio element's own play and pause, driven
through the booted shell by ``tests/web_golden/studio_app_player.mjs``."""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app_player.mjs"

CASES = [
    "player-follows-the-element",
    "seek-before-metadata",
]


@pytest.mark.parametrize("case", CASES)
def test_studio_player_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
