"""Behavioral jsdom tests for the Studio surface's app.ts wiring.

Each case boots the full shell through ``tests/web_golden/studio_app.mjs``
against a fake server and drives it the way a user does: rail clicks, hash
routes, confirm dialogs, job-progress events. The harness self-asserts and
prints "OK"; this wrapper runs one case per test so a failure names the flow.

Skips locally without node + jsdom; fails loudly under CI (VOCAL_REQUIRE_GOLDEN).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_app.mjs"
HARNESS_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
WORKER_URL_HOOKS = REPO_ROOT / "tests" / "web_golden" / "worker-url.mjs"

CASES = [
    # Library rail
    "rail-rows-read-like-home",
    "rail-collapse",
    "rail-first-load-failure",
    "rail-compare-gating",
    "rail-reloads-on-return",
    "rail-keeps-focus-on-same-list",
    # Selection and delete
    "select-and-close",
    "delete-open-session",
    "delete-errored",
    "undo-delete-open-session",
    "pagehide-sends-delete",
    "delete-failure-restores-row",
    # Retrying a failed analysis
    "retry-then-fail-again",
    "retry-then-done",
    "retry-benign-conflicts",
    "retry-failures",
    # A/B compare routing
    "compare-from-rail-then-delete-half",
    "compare-route-away",
    "load-generations",
    # Shell wiring in app.ts
    "routes-and-customize",
    "back-closes-report",
    "deep-link-boot",
    "report-hierarchy",
    "close-cancels-pending-load",
    "phrase-chips",
    "upload-follows-job-events",
    "job-failure-status",
    "runtime-download-asks-first",
    "report-asks-before-runtime-download",
    "compare-asks-before-runtime-download",
    "live-socket-origin",
    # "Hear it" sketches
    "hear-it",
    "hear-it-side-unavailable",
]


def _require_runtime() -> None:
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install node "
                "and run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the Studio app DOM tests")
    if not HARNESS_NODE_MODULES.exists():
        _skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom"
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
