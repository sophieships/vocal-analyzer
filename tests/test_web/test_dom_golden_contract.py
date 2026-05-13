"""Static pin for the analyzer success-path visibility contract.

The DOM golden test (test_dom_golden.py) runs `window.buildSummary` and
then manually replicates the visibility flips that
`renderResultPayload` performs in app.js. That manual replication can
diverge from production: if a contributor flips `classList.remove` to
`classList.add` in `renderResultPayload`, or swaps the empty-state
mechanism from `style.display = 'none'` to `setAttribute('hidden', '')`,
the golden harness keeps flipping the harness's own way and the
mismatch is invisible.

This test pins the exact four lines `renderResultPayload` is expected
to contain. It is intentionally rigid — any whitespace or wording
change to those lines forces the contributor to look at both
locations and decide what to do.
"""

from __future__ import annotations

import re
from pathlib import Path

APP_JS_PATH = (
    Path(__file__).resolve().parents[2]
    / "src/vocal_analyzer/web/static/app.js"
)

REQUIRED_FLIPS = (
    "playerBar.classList.remove('hidden');",
    "timelineContainer.classList.remove('hidden');",
    "mainContent.classList.remove('hidden');",
    "emptyState.style.display = 'none';",
)


def _strip_js_comments(source: str) -> str:
    """Remove JS line and block comments from `source`.

    The contract check below uses substring matching. Without this
    step a contributor could disable the visibility flips by
    commenting them out (`// playerBar.classList.remove(...);`) and
    the test would still see the literal text inside the comment and
    pass silently. Strings/template literals are not handled — the
    flip lines do not occur inside a string in the real code, and a
    string-wrapping mutation would still need to evaluate at runtime,
    which the DOM golden would catch separately.
    """
    block_comments_removed = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    line_comments_removed = re.sub(r"//[^\n]*", "", block_comments_removed)
    return line_comments_removed


def test_render_result_payload_visibility_contract() -> None:
    """Every required visibility flip is present verbatim in app.js.

    If this fails after an intentional UI change, update both this
    test AND `tests/web_golden/render.mjs` (renderFixture) so the
    harness keeps mirroring production. Regenerate the golden after.
    """
    source = _strip_js_comments(APP_JS_PATH.read_text(encoding="utf-8"))

    missing = [line for line in REQUIRED_FLIPS if line not in source]
    if missing:
        raise AssertionError(
            "app.js no longer contains the success-path visibility "
            "contract lines (comments stripped before matching):\n  "
            + "\n  ".join(missing)
            + "\n\nThe jsdom golden harness replicates these flips at "
            "tests/web_golden/render.mjs (renderFixture). If you "
            "intentionally changed the visibility mechanism, update "
            "both sites together and regenerate the golden with "
            "`make web-golden-update`."
        )
