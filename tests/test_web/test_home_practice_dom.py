"""DOM render tests for the Home and Practice surfaces.

Sibling to ``test_dom_golden.py`` (the analyzer dashboard golden). Where
that test pins one fixed renderer's whole-DOM snapshot, this one drives a
scenario-driven jsdom harness (``tests/web_golden/home_render.mjs``) that
boots the same shell, seeds the boot-time fetch bodies from a JSON
scenario, and serializes a target surface (``#home-view`` or
``#practice-view``).

The assertions are *targeted and structural* rather than a full golden
snapshot: each test seeds a scenario that forces one branch and asserts
the rendered structure that branch produces (a counted number of rows, a
present/absent placeholder, a present/absent meta span). That keeps the
tests pinned to the branch outcome — the thing that regresses silently —
without re-blessing a large snapshot on every incidental class tweak.

Covered branches (the issue #318 gaps):
    home.js renderRecordings (the issue's "renderPractice"):
        - the ACTIVITY_CAP cap: > cap entries render exactly `cap` rows
          plus a "Show all N recordings" expander.
        - the empty early-out: no sessions/records renders the
          "No recordings yet" placeholder and zero rows.
        - practiceRow's `percent_in_target != null` meta branch.
    home.js other blocks via D.renderLayout: hero / standing_strip /
        progress_chart / suggested_focus / recordings / this_month all
        render as data-block sections.
    practice.js finishSession (post-Stop summary): the recap headline +
        per-metric stats, and the sampleCount-gated Save button (shown
        for a voiced take, hidden for an empty/aborted take). Live-mic
        streaming is out of scope; only the post-stop DOM is driven.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "home_render.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"
SCENARIO_DIR = REPO_ROOT / "tests" / "fixtures" / "web" / "home_practice"

# home.js' ACTIVITY_CAP — the number of activity rows rendered before the
# "Show all" expander takes over. Kept here so a change to the constant
# fails this test loudly (the whole point of the cap coverage).
ACTIVITY_CAP = 6


def _require_runtime() -> None:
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


def _render(scenario: str) -> str:
    """Run the harness for a scenario fixture and return the serialized DOM."""
    scenario_path = SCENARIO_DIR / scenario
    if not scenario_path.exists():
        raise AssertionError(f"scenario fixture missing: {scenario_path}")
    try:
        proc = subprocess.run(
            ["node", str(HARNESS_ENTRYPOINT), str(scenario_path)],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=60,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stderr = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else ""
        raise AssertionError(
            f"home_render harness timed out after 60s for {scenario}.\n"
            f"--- partial stderr ---\n{stderr}"
        ) from exc
    if proc.returncode != 0:
        raise AssertionError(
            f"home_render harness exited non-zero (rc={proc.returncode}) for "
            f"{scenario}.\n--- stderr ---\n{proc.stderr}"
        )
    if proc.stderr.strip():
        # The harness routes jsdom/console errors and warns to stderr; any
        # output there is a script-load or boot-fetch regression the harness
        # is no longer suppressing, so fail loudly (same contract as the
        # analyzer golden).
        raise AssertionError(
            f"home_render harness emitted unexpected stderr for {scenario} "
            "(any output here indicates a script-load or runtime warning "
            "the harness no longer suppresses):\n" + proc.stderr
        )
    return proc.stdout


# ── Home: renderRecordings / practiceRow branches ──────────────────────────


def test_home_populated_renders_default_blocks() -> None:
    """Every default Home block renders via D.renderLayout."""
    _require_runtime()
    dom = _render("home_populated.json")
    for block in (
        "hero",
        "standing_strip",
        "progress_chart",
        "suggested_focus",
        "recordings",
        "this_month",
    ):
        assert f'data-block="{block}"' in dom, f"missing Home block: {block}"


def test_home_practice_row_renders_percent_in_target() -> None:
    """practiceRow's `percent_in_target != null` meta branch renders.

    The seeded record carries percent_in_target=72.4; the branch rounds it
    and emits a "72% in target" span. A practice row is distinguished by
    its "Practice" pill, so this also pins that the saved take renders as a
    practice row (not a plain recording).
    """
    _require_runtime()
    dom = _render("home_populated.json")
    assert ">Practice<" in dom, "saved take did not render its Practice pill"
    assert "72% in target" in dom, "percent_in_target meta branch did not render"
    # The seeded record's exercise label and median both render in the row.
    assert "Humming glide" in dom
    assert "median 190 Hz" in dom


def test_home_empty_renders_placeholder_not_rows() -> None:
    """renderRecordings' empty early-out: placeholder, no rows.

    With no sessions and no practice records the rows list is empty, so the
    recordings body is the "No recordings yet" placeholder paragraph and no
    row-rec elements render. The "Show all" expander must be absent too.
    """
    _require_runtime()
    dom = _render("home_empty.json")
    assert "No recordings yet" in dom, "empty placeholder did not render"
    assert "row-rec" not in dom, "rows rendered despite the empty early-out"
    assert "% in target" not in dom, "percent_in_target span leaked into empty state"
    assert "Show all" not in dom, "expander rendered with no overflow"


def test_home_capped_renders_only_cap_rows_with_expander() -> None:
    """renderRecordings' cap: exactly ACTIVITY_CAP rows + a Show-all expander.

    The scenario seeds ACTIVITY_CAP + 2 practice records. The capped slice
    renders exactly ACTIVITY_CAP row-rec elements and a "Show all N
    recordings" expander reporting the full count.
    """
    _require_runtime()
    dom = _render("home_capped.json")
    total = 8  # records in home_capped.json (ACTIVITY_CAP + 2)
    assert total > ACTIVITY_CAP, "fixture must exceed the cap to test it"
    row_count = dom.count('class="row-rec')
    assert row_count == ACTIVITY_CAP, (
        f"expected exactly ACTIVITY_CAP={ACTIVITY_CAP} rows under the cap, "
        f"got {row_count}"
    )
    assert f"Show all {total} recordings" in dom, "Show-all expander missing/wrong count"
    # Newest-first: the most recent take (Take 8) survives the slice; the
    # oldest (Take 1) is dropped below the fold.
    assert "Take 8" in dom, "newest record should render under the cap"
    assert "Take 1" not in dom, "oldest record should be hidden below the cap"


# ── Practice: finishSession post-Stop summary ──────────────────────────────


def test_practice_summary_renders_recap_for_voiced_take() -> None:
    """finishSession renders the recap headline, stats, and a visible Save.

    The seeded take has 8 pitch samples, 7 inside the 165-255 band -> 88%
    pitch in band; the median of {160,170,175,180,185,190,195,200} is
    (180+185)/2 = 182.5 -> "183 Hz". Over 65 s -> "1:05 practiced".
    sampleCount > 0 so the Save button is visible (not display:none).
    """
    _require_runtime()
    dom = _render("practice_summary.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert "1:05 practiced · 88% pitch in band" in dom, "recap headline wrong"
    # Per-metric stat labels the recap always emits.
    for label in ("median pitch", "formant disp.", "pitch in band", "voiced time"):
        assert f">{label}<" in dom, f"missing recap stat: {label}"
    assert ">183 Hz<" in dom, "median pitch stat did not render"
    # Save is shown for a voiced take; isolate the Save button markup so a
    # display:none on it (the empty-take branch) would fail this assertion.
    save = _save_button(dom)
    assert "display: none" not in save, "Save button hidden for a voiced take"
    assert "Discard" in dom, "Discard action missing from the recap"


def test_practice_summary_hides_save_for_empty_take() -> None:
    """finishSession hides Save when the take has no voiced samples.

    sampleCount === 0 -> the recap still shows, but the Save button is
    display:none so an empty/aborted take cannot enter the practice log.
    Median pitch/dispersion render as the em-dash placeholder.
    """
    _require_runtime()
    dom = _render("practice_summary_empty.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert "0:12 practiced · 0% pitch in band" in dom, "empty-take headline wrong"
    save = _save_button(dom)
    assert "display: none" in save, "Save button should be hidden for an empty take"
    # Discard stays available so the user can clear the empty recap.
    assert "Discard" in dom, "Discard action missing from the empty recap"


def _save_button(dom: str) -> str:
    """Return just the 'Save to practice log' button's opening tag.

    Isolating the button keeps the display:none assertions pinned to the
    Save control specifically (the gauge panel and other nodes also carry
    display styles), so a regression that flips Save's visibility is caught
    without matching an unrelated hidden node.
    """
    match = re.search(r"<button[^>]*>Save to practice log</button>", dom)
    assert match is not None, "Save to practice log button not found in recap"
    return match.group(0)
