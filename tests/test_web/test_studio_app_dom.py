"""Behavioral jsdom tests for the Studio surface's app.ts wiring.

Each case boots the full shell through ``tests/web_golden/studio_app.mjs``
against a fake server and drives it the way a user does: row clicks, hash
routes, confirm dialogs, job-progress events. The harness self-asserts and
prints "OK"; this wrapper runs one case per test so a failure names the flow.

Skips locally without node + jsdom; fails loudly under CI (VOCAL_REQUIRE_GOLDEN).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.helpers.optional_dependencies import skip_or_fail

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app.mjs"
HARNESS_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
WORKER_URL_HOOKS = REPO_ROOT / "tests" / "web_golden" / "worker-url.mjs"

CASES = [
    # Library page
    "library-reloads-on-return",
    "enter-on-the-open-row-goes-to-its-reading",
    "library-keeps-focus-on-same-list",
    # Selection
    "select-and-close",
    # A/B compare routing
    "compare-from-library-then-delete-half",
    "compare-reading-passages",
    "compare-route-away",
    "load-generations",
    # Shell wiring in app.ts
    "routes",
    "back-closes-report",
    "deep-link-boot",
    "report-hierarchy",
    "close-cancels-pending-load",
    "transcript-rows",
    "live-socket-origin",
]


def _require_runtime() -> None:
    if shutil.which("node") is None:
        skip_or_fail("node is required for the Studio app DOM tests", flag="VOCAL_REQUIRE_GOLDEN")
    if not HARNESS_NODE_MODULES.exists():
        skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom",
            flag="VOCAL_REQUIRE_GOLDEN",
        )


def run_studio_case(harness: Path, case: str) -> None:
    """Run one harness case and fail with its output unless it printed OK
    and the page reported no error."""
    _require_runtime()
    proc = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), str(harness), case],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, (
        f"{harness.name} case {case!r} exited non-zero (rc={proc.returncode}).\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    assert "OK" in proc.stdout, f"harness did not report OK:\n{proc.stdout}\n{proc.stderr}"
    assert "[console.error]" not in proc.stderr and "[jsdom]" not in proc.stderr, (
        f"the page reported an error during case {case!r}:\n{proc.stderr}"
    )


@pytest.mark.parametrize("case", CASES)
def test_studio_flow(case: str) -> None:
    run_studio_case(HARNESS, case)
