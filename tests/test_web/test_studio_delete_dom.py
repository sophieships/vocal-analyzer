"""Behavioral DOM test for the Studio library's optimistic-delete
reconciliation (#347).

A confirmed delete removes the row by re-fetching the list; if that refresh
fails transiently, the deleted row used to linger with only a console.warn.
The fix removes the row from local state the moment the server confirms, then
reconciles with the fetched truth. This drives studio-library.ts in jsdom
through the removeLocal → failing-refresh sequence and asserts the row stays
gone (and that a later successful refresh still reconciles).

Skips locally without node + jsdom; fails loudly under CI (VOCAL_REQUIRE_GOLDEN).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_delete.mjs"
HARNESS_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
WORKER_URL_HOOKS = REPO_ROOT / "tests" / "web_golden" / "worker-url.mjs"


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
        _skip_or_fail("node is required for the Studio delete DOM test")
    if not HARNESS_NODE_MODULES.exists():
        _skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


def test_confirmed_delete_survives_a_failed_refresh() -> None:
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
        f"studio_delete harness exited non-zero (rc={proc.returncode}).\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    assert "OK" in proc.stdout, f"harness did not report OK:\n{proc.stdout}\n{proc.stderr}"
