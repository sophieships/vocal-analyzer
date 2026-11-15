"""DOM-level golden test for the analyzer dashboard.

The harness loads `src/vocal_analyzer/web/static/index.html` into
jsdom, neutralizes canvas/CDN/fetch dependencies, then calls
`window.vaTestModules.renderResultPayload` (the production renderer
from web/app/studio/app.ts, re-exported by tests/web_golden/app-entry.ts)
with a canned result payload. The serialized DOM is normalized and diffed against a
committed snapshot.

Driving the real `renderResultPayload` (rather than a harness-side
re-implementation) means the snapshot observes the actual success
path: visibility flips, studio.render, timeline.setData, and the
transcript path all run through their production code.

What this catches:
    - Structural regressions in the analyzer dashboard's success-path
      render: missing cards, dropped tiles, changed class names,
      altered visible text, wrong hidden flags.
    - Wiring regressions in `renderResultPayload` itself: dropped
      visibility flips, broken try/catch arms, reordered renderer
      calls.
    - Rendering regressions in `studio.ts` (verdict, key numbers,
      perception spectrum, patch-bay cells) when the canned fixture's
      renderer output changes.
    - The app shell's markup around it (web/app/shell.ts): the sidebar,
      the phone header and the phone tab bar, as they stand on the
      Practice route the harness boots.

What this deliberately does NOT cover:
    - Canvas-rendered timeline pixel output (jsdom has no canvas 2d
      context; the harness stubs `getContext` and `timeline.render`
      becomes a no-op). The timeline container's class/visibility
      state IS covered.
    - Visual / pixel regressions (use a real browser screenshot
      diff for those — out of scope for the DOM golden).

Regenerating the snapshot:
    UPDATE_GOLDEN=1 uv run pytest tests/test_web/test_dom_golden.py

Always review the diff before committing a regenerated golden.
"""

from __future__ import annotations

import difflib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "render.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "web"
FIXTURE_PAYLOAD = FIXTURE_DIR / "analyzer_result.json"
GOLDEN_PATH = FIXTURE_DIR / "analyzer_golden.html"


def _require_runtime() -> None:
    """Require node + jsdom, with skips local-only.

    Locally the test skips cleanly when the contributor has not yet
    run `make web-golden-install`. CI must NOT skip: set
    VOCAL_REQUIRE_GOLDEN=1 (the CI workflow does this) so a missing
    runtime fails loudly instead of silently passing.
    """
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    if require_failure and os.environ.get("UPDATE_GOLDEN") == "1":
        raise AssertionError(
            "VOCAL_REQUIRE_GOLDEN=1 and UPDATE_GOLDEN=1 are mutually "
            "exclusive: the require-flag exists so CI fails loudly, "
            "and UPDATE_GOLDEN regenerates the snapshot and skips. "
            "Together they would silently bless an unreviewed golden."
        )

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. "
                "CI must install node and run 'make web-golden-install' "
                "before invoking pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the DOM golden test")
    if not HARNESS_NODE_MODULES.exists():
        _skip_or_fail(
            "tests/web_golden/node_modules is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


def _run_harness() -> str:
    """Run the jsdom harness and return the normalized DOM output."""
    try:
        proc = subprocess.run(
            ["node", str(HARNESS_ENTRYPOINT), str(FIXTURE_PAYLOAD)],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=60,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        # Surface partial output instead of a bare TimeoutExpired traceback.
        stderr = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else ""
        raise AssertionError(
            f"jsdom harness timed out after 60s.\n--- partial stderr ---\n{stderr}"
        ) from exc
    if proc.returncode != 0:
        raise AssertionError(
            f"jsdom harness exited non-zero (rc={proc.returncode}).\n--- stderr ---\n{proc.stderr}"
        )
    if proc.stderr.strip():
        # The harness routes jsdom errors to stderr; surfacing them as a
        # test failure prevents silent script-load regressions (e.g. a
        # newly-required CDN URL that the resource loader is not stubbing).
        raise AssertionError(
            "jsdom harness emitted unexpected stderr (any output here "
            "indicates a script-load or runtime warning that the harness "
            "is no longer suppressing):\n" + proc.stderr
        )
    return proc.stdout


@pytest.mark.requires_node
def test_analyzer_dom_matches_golden() -> None:
    """Rendered analyzer DOM matches the committed snapshot.

    Regenerate with `UPDATE_GOLDEN=1` if the change is intentional, and
    review the diff before committing.
    """
    _require_runtime()
    actual = _run_harness()

    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN_PATH.write_text(actual, encoding="utf-8")
        pytest.skip(
            f"UPDATE_GOLDEN=1: rewrote {GOLDEN_PATH.relative_to(REPO_ROOT)}. "
            "Review the diff and re-run without UPDATE_GOLDEN to confirm."
        )

    if not GOLDEN_PATH.exists():
        raise AssertionError(
            f"Golden file missing: {GOLDEN_PATH.relative_to(REPO_ROOT)}. "
            "Generate it with UPDATE_GOLDEN=1."
        )

    expected = GOLDEN_PATH.read_text(encoding="utf-8")
    if actual == expected:
        return

    # Write the actual output next to the golden so a developer can
    # eyeball it without having to re-run the harness manually.
    actual_path = GOLDEN_PATH.with_name(GOLDEN_PATH.stem + "_actual.html")
    actual_path.write_text(actual, encoding="utf-8")

    diff = "\n".join(
        difflib.unified_diff(
            expected.splitlines(),
            actual.splitlines(),
            fromfile=str(GOLDEN_PATH.relative_to(REPO_ROOT)),
            tofile=str(actual_path.relative_to(REPO_ROOT)),
            lineterm="",
        )
    )
    raise AssertionError(
        "Analyzer DOM golden mismatch.\n\n"
        f"Actual output written to {actual_path.relative_to(REPO_ROOT)}.\n"
        "Diff (expected -> actual):\n"
        f"{diff}\n\n"
        "If this change is intentional, regenerate the snapshot with:\n"
        "    UPDATE_GOLDEN=1 uv run pytest tests/test_web/test_dom_golden.py"
    )
