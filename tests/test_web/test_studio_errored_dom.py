"""Behavioral DOM test for the Studio library's failed rows (#348).

An analysis that errors server-side used to be invisible: the page's inflight map is
page-session-only and the done-list excludes it. studio-library.ts renders
each errored job as a failed row in its week ("Couldn't finish" chip and the
failure reason), with Try again and a ⋯ Delete recording. This drives
studio-library.ts in jsdom through render → retry → delete and asserts the
behavior end to end.

Skips locally without node + jsdom; fails loudly under CI (VOCAL_REQUIRE_GOLDEN).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from tests.helpers.optional_dependencies import skip_or_fail

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_errored.mjs"
HARNESS_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
WORKER_URL_HOOKS = REPO_ROOT / "tests" / "web_golden" / "worker-url.mjs"


def _require_runtime() -> None:
    if shutil.which("node") is None:
        skip_or_fail(
            "node is required for the Studio errored-group DOM test", flag="VOCAL_REQUIRE_GOLDEN"
        )
    if not HARNESS_NODE_MODULES.exists():
        skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom",
            flag="VOCAL_REQUIRE_GOLDEN",
        )


def test_errored_group_renders_retries_and_deletes() -> None:
    _require_runtime()
    proc = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), str(HARNESS)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, (
        f"studio_errored harness exited non-zero (rc={proc.returncode}).\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    assert "OK" in proc.stdout, f"harness did not report OK:\n{proc.stdout}\n{proc.stderr}"
