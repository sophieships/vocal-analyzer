"""jsdom render test for the Studio A/B compare view (web/app/studio/compare.ts).

Sibling to ``test_dom_golden.py`` and ``test_home_practice_dom.py``: those boot
the full shell; this one drives ``tests/web_golden/compare_render.mjs``, which
loads compare.ts and timeline.ts through tsx against a fresh jsdom window and
renders the view from a canned model. The harness self-asserts (prints "OK" on success),
so this wrapper only manages the node/jsdom runtime + surfaces failures.

What it pins:
    - the compare view mounts as a single additive #studio-compare section
      inside the Studio main column (never a rewrite of the detail pane);
    - two audio elements, one per take, with the right src;
    - the headline delta table renders one row per shared metric with a
      band-relative direction colour (mint toward / amber away);
    - the A/B switcher toggles aria-pressed, seeks the other take to the same
      position fraction, and resumes playback only if the current take was
      playing;
    - the overlay toggle is accessible, lazy, theme-aware, and delegates its
      axis ticks and palette to the shared timeline modules while labeling current targets;
    - involves()/clear() answer the delete-half + teardown bookkeeping.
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
