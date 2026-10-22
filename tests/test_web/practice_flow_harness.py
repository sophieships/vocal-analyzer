"""Runner for the jsdom Practice flow harnesses under ``tests/web_golden``.

``practice_flow.mjs`` and ``practice_recap_flow.mjs`` each boot the real Practice surface,
run every case they define in a fresh JSDOM, and print ``{case: observations}`` as JSON.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

from tests.test_web.home_practice_harness import HARNESS_DIR, REPO_ROOT, require_runtime


def run_harness(entrypoint: str) -> dict[str, Any]:
    """Run one harness under ``tests/web_golden`` and return {case: observations}."""
    require_runtime()
    proc = subprocess.run(
        ["node", str(HARNESS_DIR / entrypoint)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=180,
        check=False,
    )
    if proc.returncode != 0 or proc.stderr.strip():
        raise AssertionError(
            f"{entrypoint} harness failed (rc={proc.returncode}).\n"
            f"--- stdout ---\n{proc.stdout[:2000]}\n--- stderr ---\n{proc.stderr}"
        )
    return json.loads(proc.stdout)
