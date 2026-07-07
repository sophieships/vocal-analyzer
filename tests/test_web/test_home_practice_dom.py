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

import json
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


@pytest.fixture(scope="module")
def rendered_scenarios() -> dict[str, str]:
    """Render every scenario fixture in ONE node process, keyed by basename.

    Booting jsdom costs ~4s per node process, so the old
    one-process-per-test model paid that N times (~39s for this module).
    The harness now accepts every scenario at once and renders each in its
    own fresh JSDOM sequentially (per-scenario isolation preserved), so the
    whole module pays the boot cost once. ``_require_runtime`` runs here; a
    ``pytest.skip`` inside it skips the whole module, matching the previous
    per-test behavior.
    """
    _require_runtime()
    scenario_paths = sorted(SCENARIO_DIR.glob("*.json"))
    if not scenario_paths:
        raise AssertionError(f"no scenario fixtures found under {SCENARIO_DIR}")
    try:
        proc = subprocess.run(
            ["node", str(HARNESS_ENTRYPOINT), *[str(p) for p in scenario_paths]],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stderr = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else ""
        raise AssertionError(
            "home_render harness timed out after 120s.\n"
            f"--- partial stderr ---\n{stderr}"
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


def _render(rendered_scenarios: dict[str, str], scenario: str) -> str:
    """Return one scenario's serialized DOM from the batch render map."""
    if scenario not in rendered_scenarios:
        raise AssertionError(
            f"scenario {scenario!r} missing from the render map "
            f"(rendered: {sorted(rendered_scenarios)})"
        )
    return rendered_scenarios[scenario]


def _merged_entry_count(scenario: str) -> int:
    """Number of activity entries a scenario seeds (sessions + records).

    Derived from the scenario fixture rather than hardcoded, so editing the
    fixture's item lists can't leave a stale magic number that fails (or
    passes) the cap test for the wrong reason. Mirrors mergedActivity's
    inputs — every session and practice record becomes one entry (the
    fixtures here keep them unlinked, so none dedup away).
    """
    data = json.loads((SCENARIO_DIR / scenario).read_text(encoding="utf-8"))
    fetch = data.get("fetch", {})
    sessions = fetch.get("sessions", {}).get("items", [])
    records = fetch.get("practiceRecords", {}).get("items", [])
    return len(sessions) + len(records)


# ── Home: renderRecordings / practiceRow branches ──────────────────────────


def test_home_populated_renders_default_blocks(rendered_scenarios: dict[str, str]) -> None:
    """Every default Home block renders via D.renderLayout."""
    dom = _render(rendered_scenarios, "home_populated.json")
    for block in (
        "hero",
        "standing_strip",
        "progress_chart",
        "suggested_focus",
        "recordings",
        "this_month",
    ):
        assert f'data-block="{block}"' in dom, f"missing Home block: {block}"


def test_home_practice_row_renders_percent_in_target(
    rendered_scenarios: dict[str, str],
) -> None:
    """practiceRow's `percent_in_target != null` meta branch renders.

    The seeded record carries percent_in_target=72.4; the branch rounds it
    and emits a "72% in target" span. A practice row is distinguished by
    its "Practice" pill, so this also pins that the saved take renders as a
    practice row (not a plain recording).
    """
    dom = _render(rendered_scenarios, "home_populated.json")
    assert ">Practice<" in dom, "saved take did not render its Practice pill"
    assert "72% in target" in dom, "percent_in_target meta branch did not render"
    # The seeded record's exercise label and median both render in the row.
    assert "Humming glide" in dom
    assert "median 190 Hz" in dom


def test_home_populated_renders_both_merged_arms(rendered_scenarios: dict[str, str]) -> None:
    """renderRecordings renders both mergedActivity arms.

    home_populated.json carries one analysis session and one (unlinked)
    practice record, so mergedActivity yields two entries and the
    `entry.kind === "practice" ? practiceRow : recordingRow` ternary takes
    both arms: the practice row (Practice pill) and the recording row (label
    + "Open in Studio"). Pinning the recording arm here guards the sibling
    branch of the function the issue targets — e.g. a mergedActivity dedup
    regression that dropped or doubled the session row.
    """
    dom = _render(rendered_scenarios, "home_populated.json")
    assert dom.count('class="row-rec') == 2, "expected one practice row + one recording row"
    # The recording (analysis-session) arm: its label and the recording-only
    # "Open in Studio" action render. The practice row carries no such button
    # here (the record is unlinked), so this pins the recordingRow branch.
    assert "morning-read.wav" in dom, "recording row (session arm) did not render"
    assert "Open in Studio" in dom, "recording row's Open-in-Studio action missing"


def test_home_empty_renders_placeholder_not_rows(rendered_scenarios: dict[str, str]) -> None:
    """renderRecordings' empty early-out: placeholder, no rows.

    With no sessions and no practice records the rows list is empty, so the
    recordings body is the "No recordings yet" placeholder paragraph and no
    row-rec elements render. The "Show all" expander must be absent too.
    """
    dom = _render(rendered_scenarios, "home_empty.json")
    assert "No recordings yet" in dom, "empty placeholder did not render"
    assert "row-rec" not in dom, "rows rendered despite the empty early-out"
    assert "% in target" not in dom, "percent_in_target span leaked into empty state"
    assert "Show all" not in dom, "expander rendered with no overflow"


def test_home_linked_practice_folds_into_one_row_with_open_action(
    rendered_scenarios: dict[str, str],
) -> None:
    """A linked practice record dedups and takes practiceRow's sessionId arm.

    home_linked.json seeds a practice record whose session_id matches a
    seeded session. mergedActivity folds the bare session row into the
    practice row (one take, one row — not two), and renderRecordings'
    practiceRow takes its sessionId-truthy arm, rendering "Open in Studio"
    ON the practice row. This pins the DOM-level linked-take branch the
    unlinked fixtures never reach (the dedup logic itself is unit-tested in
    test_home_math_js.py).
    """
    dom = _render(rendered_scenarios, "home_linked.json")
    assert dom.count('class="row-rec') == 1, "linked take should collapse to a single row"
    assert ">Practice<" in dom, "the surviving row should be the practice row"
    assert "Linked humming" in dom, "practice row's exercise label missing"
    assert "Open in Studio" in dom, "linked practice row should carry the Open-in-Studio action"
    # The bare session row was folded away — its label must not surface as a
    # second, duplicate row.
    assert "linked-take.wav" not in dom, "bare session row should be suppressed after dedup"


def test_home_capped_renders_only_cap_rows_with_expander(
    rendered_scenarios: dict[str, str],
) -> None:
    """renderRecordings' cap over a MIXED, sorted stream.

    The scenario seeds 4 sessions + 4 practice records (> ACTIVITY_CAP).
    mergedActivity merges and sorts both lists newest-first, then
    renderRecordings caps the combined stream: exactly ACTIVITY_CAP row-rec
    elements render plus a "Show all N recordings" expander reporting the
    full count. The surviving rows are the newest, drawn from BOTH lists —
    so a regression that capped each list independently, or sliced before
    the merge/sort, would still leave 6 rows but the wrong ones.
    """
    dom = _render(rendered_scenarios, "home_capped.json")
    total = _merged_entry_count("home_capped.json")
    assert total > ACTIVITY_CAP, "fixture must exceed the cap to test it"
    row_count = dom.count('class="row-rec')
    assert row_count == ACTIVITY_CAP, (
        f"expected exactly ACTIVITY_CAP={ACTIVITY_CAP} rows under the cap, got {row_count}"
    )
    assert f"Show all {total} recordings" in dom, "Show-all expander missing/wrong count"
    # The capped slice spans both arms: the newest entries are a mix of a
    # session row and a practice row (pinning the cap runs over the merged,
    # sorted stream — not one list).
    assert "newest-session.wav" in dom, "newest session should survive the cap"
    assert "Take 7" in dom, "newest practice record should survive the cap"
    # The two oldest entries (one per list) are dropped below the fold.
    assert "oldest-session.wav" not in dom, "oldest session should be hidden below the cap"
    assert "Take 1" not in dom, "oldest practice record should be hidden below the cap"


# ── Practice: finishSession post-Stop summary ──────────────────────────────


def test_practice_summary_renders_recap_for_voiced_take(
    rendered_scenarios: dict[str, str],
) -> None:
    """finishSession renders the recap headline, stats, and a visible Save.

    The seeded take has 8 pitch samples, 7 inside the 165-255 band -> 88%
    pitch in band; the median of {160,170,175,180,185,190,195,200} is
    (180+185)/2 = 182.5 -> "183 Hz". Over 65 s -> "1:05 practiced".
    sampleCount > 0 so the Save button is visible (not display:none).
    """
    dom = _render(rendered_scenarios, "practice_summary.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert "1:05 practiced · 88% pitch in band" in dom, "recap headline wrong"
    # Per-metric stat labels the recap always emits.
    for label in ("median pitch", "formant disp.", "pitch in band", "voiced time"):
        assert f">{label}<" in dom, f"missing recap stat: {label}"
    assert ">183 Hz<" in dom, "median pitch stat did not render (.toFixed(0) of 182.5)"
    # The dispersion stat uses a different formatter (L.roundStep(_, 10), not
    # toFixed): median of {1180,1200,1250,1300} = 1225 -> rounded to 1230.
    assert ">1230 Hz<" in dom, "formant dispersion stat did not render via roundStep"
    # Save is shown for a voiced take; isolate the Save button markup so a
    # display:none on it (the empty-take branch) would fail this assertion.
    save = _save_button(dom)
    assert "display: none" not in save, "Save button hidden for a voiced take"
    assert "Discard" in dom, "Discard action missing from the recap"


def test_practice_summary_hides_save_for_empty_take(rendered_scenarios: dict[str, str]) -> None:
    """finishSession hides Save when the take has no voiced samples.

    sampleCount === 0 -> the recap still shows, but the Save button is
    display:none so an empty/aborted take cannot enter the practice log.
    Median pitch/dispersion render as the em-dash placeholder.
    """
    dom = _render(rendered_scenarios, "practice_summary_empty.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert "0:12 practiced · 0% pitch in band" in dom, "empty-take headline wrong"
    save = _save_button(dom)
    assert "display: none" in save, "Save button should be hidden for an empty take"
    # With no samples, median pitch is null -> the recap stat renders the
    # em-dash placeholder. Pin it to the median-pitch stat cell specifically
    # (value div immediately followed by its "median pitch" label) so the
    # `medianPitch == null ? "—" : ...` branch is asserted, not just any —.
    assert re.search(
        r'<div class="mono text-2xl font-600">—</div>\s*'
        r'<div class="text-\[\.6rem\] kicker justify-center mt-1\.5">median pitch</div>',
        dom,
    ), "empty-take median pitch did not render the em-dash placeholder"
    # Discard stays available so the user can clear the empty recap.
    assert "Discard" in dom, "Discard action missing from the empty recap"


def test_practice_summary_renders_resonance_stat_when_targeted(
    rendered_scenarios: dict[str, str],
) -> None:
    """finishSession adds the 'resonance in zone' stat when a band was targeted.

    The conditional `if (state.resonanceTarget && state.resStableS > 0)`
    stat is absent from the always-on scenarios (they target no resonance
    band). This scenario sets resonanceTarget and resStableSeconds > 0, so
    the extra stat renders: 18 of 30 settled seconds in zone -> 60%. The
    baseline stats still render alongside it.
    """
    dom = _render(rendered_scenarios, "practice_summary_resonance.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert ">resonance in zone<" in dom, "resonance-in-zone stat branch did not render"
    assert re.search(
        r'<div class="mono text-2xl font-600">60%</div>\s*'
        r'<div class="text-\[\.6rem\] kicker justify-center mt-1\.5">resonance in zone</div>',
        dom,
    ), "resonance-in-zone percentage did not render as expected"
    # The baseline stats still render in the same recap.
    for label in ("median pitch", "pitch in band", "voiced time"):
        assert f">{label}<" in dom, f"missing baseline recap stat: {label}"


def test_practice_blind_feedback_hides_gauges_but_stats_accumulate(
    rendered_scenarios: dict[str, str],
) -> None:
    """Blind feedback mode hides the live gauges and reveals the ear-first card,
    while the session tallies keep accruing from streamed packets.

    The scenario seeds surface_display.practice.feedback_mode = "blind" and
    drives five voiced, in-band packets through the live handlePacket path
    (no finishSession). The practice main carries data-fb="blind" (CSS hides
    the gauge zone, shows the blind card), and the "This session" stat cells
    render accumulated values — proving the fade is display-only.
    """
    dom = _render(rendered_scenarios, "practice_blind_feedback.json")
    # The fade attribute drives the CSS that hides the gauges / shows the card.
    assert 'data-fb="blind"' in dom, "blind feedback mode did not set data-fb"
    assert "blind-card" in dom, "the ear-first blind card is not in the DOM"
    assert "Just you and your ear." in dom, "blind card copy missing"
    # Stats accumulated despite the gauges being hidden: all five packets were
    # voiced and in band, so pitch-in-band reads 100%.
    assert ">100%<" in dom, "session stats did not accumulate under blind mode"
    # The feedback control itself renders the three modes.
    for label in ("Guide", "Glance", "Blind"):
        assert f">{label}<" in dom, f"feedback control missing the {label} option"


def test_practice_live_contour_score_renders_from_packets(
    rendered_scenarios: dict[str, str],
) -> None:
    """A drill exercise's live contour strip renders from streamed
    packet.exercise scores.

    The scenario arms a pitch-glide drill via the session plan, then drives
    three voiced, within-tolerance exercise-frame scores. The contour strip
    (data-block=exercise_contour) shows and its on-contour percentage reads
    100% (all three frames within tolerance).
    """
    dom = _render(rendered_scenarios, "practice_contour_score.json")
    assert 'data-block="exercise_contour"' in dom, "exercise contour strip missing"
    assert "Pitch Glide contour" in dom, "contour strip did not label its exercise"
    assert "on contour 100%" in dom, "on-contour percentage did not accumulate to 100%"
    # The armed exercise also surfaces its external-focus cue card.
    assert 'data-block="cue"' in dom, "external-focus cue card missing"
    assert "Let the note float up." in dom, "cue copy did not render"


def test_practice_recap_is_ear_first_with_listen_back_and_gated_numbers(
    rendered_scenarios: dict[str, str],
) -> None:
    """The redesigned recap leads with the ear: a listen-back player for the
    held take, a 1-5 self-rating, and the objective numbers blurred until the
    take is rated (or explicitly revealed).

    The scenario seeds a held take (heldJobId) and two prior Pitch Glide records
    averaging 70% in band; the take reads 100% in band, so the delta caption
    reports the gain. The numbers block still carries the `blurred` gate class
    (unrated in the render), proving the ear-first reveal.
    """
    dom = _render(rendered_scenarios, "practice_recap_earfirst.json")
    assert 'data-block="summary"' in dom, "recap block missing"
    # Listen-back player for the held take.
    assert "Listen back first" in dom, "listen-back player missing for a held take"
    assert "<audio" in dom, "recap audio element missing"
    assert "/jobs/held-abc123/audio" in dom, "audio not pointed at the held take"
    # Ear-first self-rating with the numbers gated behind the `blurred` class.
    assert "by ear — before the numbers" in dom, "self-rating prompt missing"
    assert 'class="rate-dot"' in dom, "self-rating dots missing"
    assert "recap-numbers blurred" in dom, "numbers should stay blurred until rated"
    assert "show the numbers without rating" in dom, "the reveal escape hatch is missing"
    # Delta vs the user's recent average (100% take vs a 70% average = +30).
    assert "Up 30 points from your recent 70% average." in dom, "recap delta caption wrong"


def test_practice_guided_ladder_renders_from_session_plan(
    rendered_scenarios: dict[str, str],
) -> None:
    """A server session_plan renders the guided ladder: four ordered stage
    rungs (warmup active, the rest upcoming), the plan title/rationale, and the
    'switch to free practice' escape hatch. The active rung also arms its
    exercise, so the carryover rung's 'no gauges' meta is visible.
    """
    dom = _render(rendered_scenarios, "practice_guided_ladder.json")
    assert 'data-block="session_plan"' in dom, "session ladder block missing"
    assert "Today's session" in dom, "ladder kicker missing"
    assert "Bright &amp; steady" in dom or "Bright & steady" in dom, "plan title missing"
    assert "leans brighter" in dom, "plan rationale missing"
    # Four stage rungs: the first (warmup) active, the others upcoming.
    assert dom.count('class="stage stage-') == 4, "expected four ladder rungs"
    assert 'class="stage stage-active"' in dom, "the first rung should be active"
    assert dom.count('class="stage stage-upcoming"') == 3, "remaining rungs should be upcoming"
    # The carryover rung declares it is ear-first (no gauges).
    assert "no gauges" in dom, "carryover rung should note it has no gauges"
    # The escape hatch is present.
    assert "switch to free practice" in dom, "free-practice escape hatch missing"


def test_practice_carryover_stage_forces_blind_over_saved_guide(
    rendered_scenarios: dict[str, str],
) -> None:
    """A carryover stage is ear-first by design: with the saved feedback mode
    explicitly "guide", arming the carryover rung must still force
    data-fb="blind" (gauges hidden, blind card shown) and lock the segmented
    control (disabled buttons) so the fade cannot be toggled back mid-stage."""
    dom = _render(rendered_scenarios, "practice_carryover_blind.json")
    assert 'data-fb="blind"' in dom, "carryover stage did not force blind"
    assert "Just you and your ear." in dom, "blind card missing on the carryover stage"
    # The control is locked: every mode button disabled with the ear-first hint.
    assert dom.count("This stage is ear-first") >= 3, "feedback control not locked"


def test_practice_recap_first_take_copy_when_no_records_exist(
    rendered_scenarios: dict[str, str],
) -> None:
    """With a genuinely empty practice log the recap says this is the first
    take for the exercise (nothing to compare against) — distinct from the
    records-fetch-failure copy, which must never claim "your first"."""
    dom = _render(rendered_scenarios, "practice_recap_first_take.json")
    assert 'data-block="summary"' in dom, "recap block missing"
    assert "your first for this exercise" in dom, "first-take fallback copy missing"
    # No held take in this scenario, so the listen-back player stays hidden.
    assert "/jobs/" not in dom, "no audio URL should render without a held take"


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
