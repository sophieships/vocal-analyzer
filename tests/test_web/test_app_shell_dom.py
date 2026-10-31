"""Behavioral jsdom tests for the app shell: routes, the sidebar, the phone header and tab bar.

Each case boots index.html through ``tests/web_golden/shell_routes.mjs`` and drives the
hash routes the way a page load and a link do. The harness self-asserts and prints "OK";
this wrapper runs one case per test so a failure names the flow. Layout (which header shows
at which width, hit areas, scrolling) needs the compiled stylesheet and is covered by
tests/e2e/phone-layout.spec.mjs and tests/e2e/layout.spec.mjs.

Skips locally without node + jsdom; fails loudly under CI (VOCAL_REQUIRE_GOLDEN).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS = REPO_ROOT / "tests" / "web_golden" / "shell_routes.mjs"
HARNESS_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
WORKER_URL_HOOKS = REPO_ROOT / "tests" / "web_golden" / "worker-url.mjs"

CASES = [
    "legacy-route-redirects",
    "bare-url-opens-practice",
    "current-page",
    "transport-state",
    "theme-toggle",
    "offline-chip",
    "header-states",
]


def _require_runtime() -> None:
    message = None
    if shutil.which("node") is None:
        message = "node is required for the app shell DOM tests"
    elif not HARNESS_NODE_MODULES.exists():
        message = "tests/web_golden/node_modules is missing — run 'make web-golden-install'"
    if message is None:
        return
    if os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1":
        raise AssertionError(f"VOCAL_REQUIRE_GOLDEN=1 but {message}.")
    pytest.skip(message)


@pytest.mark.parametrize("case", CASES)
def test_app_shell(case: str) -> None:
    _require_runtime()
    proc = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), str(HARNESS), case],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, (
        f"shell_routes harness case {case!r} exited non-zero (rc={proc.returncode}).\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    assert "OK" in proc.stdout, f"harness did not report OK:\n{proc.stdout}\n{proc.stderr}"
    assert "[console.error]" not in proc.stderr and "[jsdom]" not in proc.stderr, (
        f"the page reported an error during case {case!r}:\n{proc.stderr}"
    )
