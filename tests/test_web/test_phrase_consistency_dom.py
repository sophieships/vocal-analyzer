"""jsdom render test for the Studio phrase-consistency chips.

Drives ``tests/web_golden/phrase_render.mjs``, which renders the chips into a
minimal DOM with a transcript card and self-asserts (prints "OK"). This wrapper
manages the node/jsdom runtime and surfaces failures; the pure phrase math is
covered by test_phrase_logic_js.py.

What it pins:
    - the chips mount as an additive #phrase-consistency-card immediately
      before the transcript card (never a rewrite of the transcript);
    - one chip per phrase, drifted phrases carry the excursion + word name;
    - re-render replaces rather than appends;
    - graceful degrade without a transcript (chips render, no word names) and
      with no target band (the card is removed).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "phrase_render.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"


def _require_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI (see siblings)."""
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install node "
                "and run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the phrase-consistency DOM test")
    if not HARNESS_NODE_MODULES.exists():
        _skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


def test_phrase_chips_render() -> None:
    _require_runtime()
    proc = subprocess.run(
        ["node", str(HARNESS_ENTRYPOINT)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, (
        f"phrase harness exited non-zero (rc={proc.returncode}).\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    assert "OK" in proc.stdout, f"harness did not report OK.\nstdout:\n{proc.stdout}"
