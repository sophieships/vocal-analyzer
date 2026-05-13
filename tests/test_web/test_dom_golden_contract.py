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


def test_render_result_payload_visibility_contract() -> None:
    """Every required visibility flip is present verbatim in app.js.

    If this fails after an intentional UI change, update both this
    test AND `tests/web_golden/render.mjs` (renderFixture) so the
    harness keeps mirroring production. Regenerate the golden after.
    """
    source = APP_JS_PATH.read_text(encoding="utf-8")

    missing = [line for line in REQUIRED_FLIPS if line not in source]
    if missing:
        raise AssertionError(
            "app.js no longer contains the success-path visibility "
            "contract lines:\n  "
            + "\n  ".join(missing)
            + "\n\nThe jsdom golden harness replicates these flips at "
            "tests/web_golden/render.mjs (renderFixture). If you "
            "intentionally changed the visibility mechanism, update "
            "both sites together and regenerate the golden with "
            "`make web-golden-update`."
        )
