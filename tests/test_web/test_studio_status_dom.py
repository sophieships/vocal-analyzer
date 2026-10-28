"""Behavioral DOM test for the Studio's notices and reading states (#1082).

Drives ``web/app/studio/studio-notices.ts`` through ``tests/web_golden/studio_status.mjs``: the
followed job and its phases, Cancel, the analyzer download, each failure code with Try again and
Delete, a missing id, offline and failed loads, missing parts, ordering, Dismiss and focus. The
harness self-asserts and prints "OK".

Skips locally without node + jsdom; fails loudly under CI (VOCAL_REQUIRE_GOLDEN).
"""

from __future__ import annotations

import subprocess

from tests.test_web.test_studio_errored_dom import REPO_ROOT, WORKER_URL_HOOKS, _require_runtime

HARNESS = REPO_ROOT / "tests" / "web_golden" / "studio_status.mjs"


def test_studio_notices_states_actions_and_focus() -> None:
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
        f"studio_status harness exited non-zero (rc={proc.returncode}).\n"
        f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
    assert "OK" in proc.stdout, f"harness did not report OK:\n{proc.stdout}\n{proc.stderr}"
