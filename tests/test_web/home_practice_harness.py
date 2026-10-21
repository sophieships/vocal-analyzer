"""The jsdom scenario harness behind the Home and Practice DOM tests.

``tests/web_golden/home_render.mjs`` boots the app shell, seeds the boot-time fetch bodies from
a JSON scenario under ``tests/fixtures/web/home_practice``, and serializes the target surface.
``render_all`` renders every scenario in one node process; the ``rendered_scenarios`` fixture in
``conftest.py`` runs it once per session, and ``scenario_dom`` returns one scenario's DOM.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "home_render.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"
SCENARIO_DIR = REPO_ROOT / "tests" / "fixtures" / "web" / "home_practice"
STATIC_DIR = REPO_ROOT / "src" / "vocal_analyzer" / "web" / "static"


def require_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors ``test_dom_golden.py``: locally the test skips cleanly when
    the contributor has not run ``make web-golden-install``; CI sets
    ``VOCAL_REQUIRE_GOLDEN=1`` so a missing runtime fails instead of
    silently passing.
    """
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install "
                "node and run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the Home/Practice DOM test")
    if not HARNESS_NODE_MODULES.exists():
        _skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


def render_all() -> dict[str, str]:
    """Render every scenario fixture in ONE node process, keyed by basename.

    The old process stayed alive for Home's ~4s cold-boot fallback timer after
    its useful work. The harness accepts every scenario at once, renders each
    in its own fresh JSDOM sequentially, and closes every window after
    serialization. ``require_runtime`` runs here; a ``pytest.skip`` inside it
    skips every test that uses the rendered scenarios.
    """
    require_runtime()
    scenario_paths = sorted(SCENARIO_DIR.glob("*.json"))
    if not scenario_paths:
        raise AssertionError(f"no scenario fixtures found under {SCENARIO_DIR}")
    # --no-sparkplug: under CPU contention Node 24's V8 sometimes segfaults
    # (rc -11) in a major GC started from a Sparkplug baseline-code prologue
    # (ClearStaleLeftTrimmedPointerVisitor, #736). Without the baseline tier
    # that code path is never taken.
    argv = ["node", "--no-sparkplug", str(HARNESS_ENTRYPOINT)]
    try:
        proc = subprocess.run(
            [*argv, *[str(p) for p in scenario_paths]],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stderr = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else ""
        raise AssertionError(
            f"home_render harness timed out after 120s.\n--- partial stderr ---\n{stderr}"
        ) from exc
    if proc.returncode != 0:
        raise AssertionError(
            f"home_render harness exited non-zero (rc={proc.returncode}).\n"
            f"--- stderr ---\n{proc.stderr}"
        )
    if proc.stderr.strip():
        # The harness routes jsdom/console errors and warns to stderr; any
        # output there is a script-load or boot-fetch regression the harness
        # is no longer suppressing, so fail loudly (same contract as the
        # analyzer golden).
        raise AssertionError(
            "home_render harness emitted unexpected stderr "
            "(any output here indicates a script-load or runtime warning "
            "the harness no longer suppresses):\n" + proc.stderr
        )
    return json.loads(proc.stdout)


def scenario_dom(rendered_scenarios: dict[str, str], scenario: str) -> str:
    """Return one scenario's serialized DOM from the batch render map."""
    if scenario not in rendered_scenarios:
        raise AssertionError(
            f"scenario {scenario!r} missing from the render map "
            f"(rendered: {sorted(rendered_scenarios)})"
        )
    return rendered_scenarios[scenario]
