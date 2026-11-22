"""jsdom render test for Studio's Compare (web/app/studio/compare.ts).

Sibling to ``test_dom_golden.py`` and ``test_practice_recap_dom.py``: those boot
the full shell; this one drives ``tests/web_golden/compare_render.mjs``, which
loads compare.ts and timeline.ts through tsx against a fresh jsdom window and
renders the view from a canned model. The harness self-asserts (prints "OK" on success),
so this wrapper only manages the node/jsdom runtime + surfaces failures.

What it pins:
    - the compare view mounts as a single additive #studio-compare section
      inside the Studio main column, above the detail pane;
    - the header names both takes by date, older first, takes focus, and Close leaves;
    - one audio per take; "Hear <date>" keeps the place and resumes only a playing take;
    - the overlay strokes the older take at --chart-older-take-alpha (.45) in the same hue;
    - "What moved" shows each metric with both dots and the Delta since the older take, or
      "Method changed" with a Re-analyze of the older take;
    - setBusy() disables that Re-analyze while it runs, and clear() tears the view down.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "compare_render.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"
WORKER_URL_HOOKS = HARNESS_DIR / "worker-url.mjs"


def _require_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors ``test_dom_golden.py``: CI sets ``VOCAL_REQUIRE_GOLDEN=1`` so a
    missing runtime fails instead of silently passing; locally the test skips
    cleanly when ``make web-golden-install`` has not been run.
    """
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install node "
                "and run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the compare DOM test")
    if not HARNESS_NODE_MODULES.exists():
        _skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


def test_compare_view_renders() -> None:
    _require_runtime()
    proc = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), str(HARNESS_ENTRYPOINT)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, (
        f"compare harness exited non-zero (rc={proc.returncode}).\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    assert "OK" in proc.stdout, f"harness did not report OK.\nstdout:\n{proc.stdout}"
