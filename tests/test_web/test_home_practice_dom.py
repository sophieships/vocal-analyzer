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
    home.ts renderRecordings (the issue's "renderPractice"):
        - the ACTIVITY_CAP cap: > cap entries render exactly `cap` rows
          plus a "Show all N recordings" expander.
        - the empty early-out: no sessions/records renders the
          "No recordings yet" placeholder and zero rows.
        - practiceRow's `percent_in_target != null` meta branch.
    home.ts other blocks via D.renderLayout: hero / standing_strip /
        progress_chart / suggested_focus / recordings / this_month all
        render as data-block sections.
    practice.ts finishSession (post-Stop summary): the recap headline +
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
from html.parser import HTMLParser
from pathlib import Path

import pytest

pytestmark = pytest.mark.xdist_group(name="home_practice_dom")

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "home_render.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"
SCENARIO_DIR = REPO_ROOT / "tests" / "fixtures" / "web" / "home_practice"
STATIC_DIR = REPO_ROOT / "src" / "vocal_analyzer" / "web" / "static"

# home.ts' ACTIVITY_CAP — the number of activity rows rendered before the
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

    The old process stayed alive for Home's ~4s cold-boot fallback timer after
    its useful work. The harness accepts every scenario at once, renders each
    in its own fresh JSDOM sequentially, and closes every window after
    serialization. ``_require_runtime`` runs here; a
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
    and emits a "72% in the target band" span. A practice row is distinguished by
    its "Practice" pill, so this also pins that the saved take renders as a
    practice row (not a plain recording).
    """
    dom = _render(rendered_scenarios, "home_populated.json")
    assert ">Practice<" in dom, "saved take did not render its Practice pill"
    assert "72% in the target band" in dom, "percent_in_target meta branch did not render"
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


def test_home_long_metadata_meta_lines_wrap_in_both_row_types(
    rendered_scenarios: dict[str, str],
) -> None:
    """recordingRow and practiceRow wrap their meta lines, like clusterRow.

    home_long_meta.json renders both row types with every meta field they
    have: a prior-year date (so dateLabel spells the year out), an hour-plus
    duration, and — on the practice record — both optional fields at once.
    The meta line lives in the row's `min-w-0 flex-1` box next to `shrink-0`
    actions. That box shrinks, and so do the spans inside it, but they stop
    at min-content: once those widths sum past the box, an unwrapped line
    overflows and paints over Open in Studio and the delete button.
    clusterRow already wrapped; these two did not (#475).

    jsdom has no layout engine, so this asserts the mechanism rather than
    measuring the overlap: every meta line rendered by the scenario carries
    `flex-wrap`, and the two rows it renders really are one recordingRow and
    one practiceRow — clusterRow also emits `row-rec` and a Practice pill, so
    the practice row is identified by its delete button, which a collapsed
    cluster never renders. The long labels ride along on the title line,
    which stays `truncate` — the name is the one field that must NOT wrap the
    row open.

    Date assertions avoid formatted dates on purpose: dateLabel ends in
    `toLocaleDateString(undefined, …)` and the harness pins neither TZ nor
    locale, so this checks the spelled-out year (which survives any Gregorian
    locale, though not a Buddhist or Persian calendar) plus the duration and
    metric spans, which are plain string concatenation and so format
    identically everywhere — the same care test_recordings_format_js.py takes.
    """
    dom = _render(rendered_scenarios, "home_long_meta.json")
    assert dom.count('class="row-rec') == 2, "expected one recording row + one practice row"
    assert "Open in Studio" in dom, "recording row missing (its meta line is half the contract)"
    assert 'aria-label="Delete Sustained vowel ladder' in dom, (
        "practice row missing (a collapsed clusterRow would satisfy the "
        "row-rec count and the Practice pill, but renders no delete button)"
    )

    meta_classes = [
        classes
        for classes in re.findall(r'class="([^"]*)"', dom)
        if {"mt-1", "flex"} <= set(classes.split())
    ]
    assert len(meta_classes) == 2, f"expected one meta line per row, got {meta_classes}"
    for classes in meta_classes:
        assert "flex-wrap" in classes.split(), (
            f"meta line {classes!r} cannot wrap — long metadata will paint over "
            "the row's shrink-0 actions"
        )

    # The class only does something while the bundle still compiles it: the
    # utility is generated from the @source globs over static/**/*.js, so a
    # narrowed glob would leave all three meta lines inert with this test green.
    bundle = (STATIC_DIR / "dist" / "app.css").read_text()
    assert re.search(r"\.flex-wrap\s*\{[^}]*flex-wrap\s*:\s*wrap", bundle), (
        "the committed bundle no longer defines the flex-wrap utility — either "
        "the @source globs stopped scanning static/**/*.js, or the bundle is "
        "stale (run 'make css')"
    )

    # The fixture really is the every-field case (a bare "Jan 5 · 0:45" would
    # pass the class assertions above while testing nothing). The two years are
    # the rows' own: with one session the progress chart stays in its empty
    # state, so no axis label emits a year — seed a second session and this
    # count moves for a reason that has nothing to do with wrapping.
    assert dom.count("2025") == 2, "both rows should carry a spelled-out prior year"
    for text in ("62:05", "median 188 Hz", "73:02", "69% in the target band", "median 196 Hz"):
        assert text in dom, f"long-metadata fixture stopped rendering {text!r}"
    assert dom.count('class="font-600 truncate"') == 2, (
        "the long names must stay on a truncating title line, not wrap the row open"
    )


def test_home_empty_renders_placeholder_not_rows(rendered_scenarios: dict[str, str]) -> None:
    """renderRecordings' empty early-out: placeholder, no rows.

    With no sessions and no practice records the rows list is empty, so the
    recordings body is the "No recordings yet" placeholder paragraph and no
    row-rec elements render. The "Show all" expander must be absent too.
    """
    dom = _render(rendered_scenarios, "home_empty.json")
    assert "No recordings yet" in dom, "empty placeholder did not render"
    assert "row-rec" not in dom, "rows rendered despite the empty early-out"
    assert "% in the target band" not in dom, "percent_in_target span leaked into empty state"
    assert "Show all" not in dom, "expander rendered with no overflow"


def _strip_text(dom: str) -> str:
    """The standing strip's visible text, tags removed and whitespace collapsed."""
    start = dom.index('data-block="standing_strip"')
    strip = dom[start : dom.rindex("<", start, dom.index("data-block=", start + 1))]
    return " ".join(re.sub(r"<[^>]+>", " ", strip).split())


def test_home_empty_strip_claims_no_change_and_names_each_target_once(
    rendered_scenarios: dict[str, str],
) -> None:
    """With no takes there is no change to report and no distance to a band.

    No cell shows a delta chip ("steady" would claim a measured change), and a
    cell with a band prints its target once instead of repeating it where the
    distance to the band would go.
    """
    text = _strip_text(_render(rendered_scenarios, "home_empty.json"))
    assert "steady" not in text
    assert "Target 3.0–6.0 ST" in text  # noqa: RUF001
    assert text.count("Target") == 1, text


def _hero_heading(dom: str) -> str:
    """The text of the Home hero's h1."""
    start = dom.index('data-block="hero"')
    match = re.search(r"<h1[^>]*>([^<]*)</h1>", dom[start:])
    assert match, "hero heading missing"
    return match.group(1)


def test_home_first_visit_greets_a_new_device(rendered_scenarios: dict[str, str]) -> None:
    """A device with no sessions and no practice records is not welcomed back."""
    assert _hero_heading(_render(rendered_scenarios, "home_empty.json")) == "Welcome."


@pytest.mark.parametrize(
    "scenario",
    [
        "home_populated.json",  # sessions and practice records
        "home_hero_trend.json",  # practice records only
        "home_vtl_cm.json",  # sessions only
    ],
)
def test_home_returning_device_is_welcomed_back(
    rendered_scenarios: dict[str, str], scenario: str
) -> None:
    """Any session or practice record on the device means a returning visit."""
    assert _hero_heading(_render(rendered_scenarios, scenario)) == "Welcome back."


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


def test_home_clustered_session_collapses_takes_into_one_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """A multi-take practice session renders as one collapsed cluster row.

    home_clustered.json seeds three takes of the same exercise on the same
    day (plus a lone earlier take of the same exercise). clusterPractice
    folds the three same-day takes into one cluster; renderRecordings
    renders it as a single collapsed row with the aggregate meta (take
    count, total time, median % in target) and the delta vs the previous
    same-exercise session. The individual takes stay hidden until expanded,
    so only two rows render (the cluster + the lone earlier take) and only
    two Practice pills appear.
    """
    dom = _render(rendered_scenarios, "home_clustered.json")
    # One collapsed cluster row + one single practice row = 2 rows, not 4.
    assert dom.count('class="row-rec') == 2, "3 same-day takes should collapse to one row"
    assert dom.count(">Practice<") == 2, "takes stay hidden until expanded (2 pills, not 4)"
    # The cluster's aggregate meta renders.
    assert "3 takes" in dom, "cluster take count missing"
    assert "2:00" in dom, "cluster total practiced time missing"
    assert "median 70% in the target band" in dom, "cluster median % in target missing"
    # The delta vs the previous same-exercise session (70% up from 50%).
    assert "20% vs last time" in dom, "cluster delta vs last session missing"
    # Two practiced days (Jan 5 + Jan 12) -> the consistency row goes plural.
    assert "2 days this month" in dom, "plural practiced-days copy missing"
    # The row is an expandable cluster (carries the data-cluster hook + toggle).
    assert "data-cluster=" in dom, "cluster row should carry its data-cluster key"
    assert 'aria-expanded="false"' in dom, "cluster starts collapsed"


def test_home_hero_appends_practice_trend_clause(
    rendered_scenarios: dict[str, str],
) -> None:
    """The hero subline appends a trend clause when practice trends toward band.

    home_hero_trend.json seeds three practice sessions whose median pitch
    climbs from below the target band into it. practiceTrend clears its
    honesty thresholds, so heroSubline appends 'Your practice medians have
    climbed 15 Hz toward your band over 2 weeks.' (No analyzed take, so the
    first sentence is the upload prompt.)
    """
    dom = _render(rendered_scenarios, "home_hero_trend.json")
    assert 'data-block="hero"' in dom, "hero block missing"
    assert "Your practice medians have" in dom, "trend clause missing"
    assert "climbed 15 Hz" in dom, "trend movement wrong/missing"
    assert "toward your band over 2 weeks" in dom, "trend span phrasing wrong/missing"


def test_home_progress_chart_renders_practice_only(
    rendered_scenarios: dict[str, str],
) -> None:
    """With zero analyzed sessions, the chart still plots practice sessions.

    home_hero_trend.json has NO analyzed sessions and three practice
    clusters — the practice-heavy, upload-light shape the practice series
    exists for. The chart renders the practice series alone (dashed azure
    line), draws no analyzed line, shows no legend (a single-series chart
    needs no key — assert via the legend's Analyzed entry, which only ever
    renders in the legend), and the subtitle names the practice sessions.
    """
    dom = _render(rendered_scenarios, "home_hero_trend.json")
    assert 'data-block="progress_chart"' in dom, "progress chart block missing"
    assert 'stroke-dasharray="2 4"' in dom, "practice-only chart should draw the practice line"
    assert 'fill="var(--azure)"' in dom, "practice-only chart should draw azure points"
    assert ">Analyzed<" not in dom, "single-series chart must not render a legend"
    assert "Across your last 3 practice sessions" in dom, "subtitle should name the plotted series"


def test_home_hero_omits_trend_clause_on_sparse_practice(
    rendered_scenarios: dict[str, str],
) -> None:
    """No trend claim on sparse data: home_populated has one practice record,
    so the hero must NOT assert a practice trend (honesty threshold)."""
    dom = _render(rendered_scenarios, "home_populated.json")
    assert 'data-block="hero"' in dom, "hero block missing"
    assert "practice medians have" not in dom, "a single session must not trigger a trend claim"


def test_home_this_month_shows_practiced_days_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """this_month renders the neutral practiced-days consistency row.

    home_populated.json seeds one practice record in the frozen current
    month (Jan), so the consistency row reports "1 day this month" (neutral
    copy, no streak-shame). The existing three stat cells still render
    alongside it.
    """
    dom = _render(rendered_scenarios, "home_populated.json")
    assert 'data-block="this_month"' in dom, "this_month block missing"
    assert "1 day this month" in dom, "practiced-days consistency copy missing/wrong"
    # The dot row is an accessible image with a neutral label.
    assert "1 day practiced this month" in dom, "practiced-days aria-label missing"
    # No punitive/broken-streak framing in the consistency row.
    assert "broken" not in dom.lower(), "consistency row must not use broken-streak framing"
    # The existing stat cells stay.
    for label in ("sessions", "day streak", "practiced"):
        assert f">{label}<" in dom, f"missing this_month stat cell: {label}"


def test_home_clustered_expand_renders_the_individual_takes(
    rendered_scenarios: dict[str, str],
) -> None:
    """Clicking the cluster toggle renders the expanded take rows at runtime.

    home_clustered_expanded.json seeds the same records as home_clustered
    and clicks the cluster's expand toggle post-paint (the harness `clicks`
    hook), driving clusterRow's expanded branch for real: the three same-day
    takes render as indented practiceRow rows, each with its own percent
    meta, and the toggle flips to aria-expanded=true. The lone earlier take
    stays a separate collapsed row (1 header + 3 takes + 1 single = 5 rows).
    """
    dom = _render(rendered_scenarios, "home_clustered_expanded.json")
    assert dom.count('class="row-rec') == 5, "expanded cluster should render its 3 take rows"
    assert 'aria-expanded="true"' in dom, "toggle should read expanded after the click"
    # Each expanded take keeps its own meta (all three per-take percents).
    for pct in ("60% in the target band", "70% in the target band", "80% in the target band"):
        assert pct in dom, f"expanded take meta missing: {pct}"


def test_home_cluster_delta_decline_stays_neutral(
    rendered_scenarios: dict[str, str],
) -> None:
    """A declining or flat session delta renders supportive, never punitive.

    home_cluster_delta_decline.json seeds a Glide pair whose median % in
    target dropped (75 -> 55) and a Stair pair that held flat (60 -> 60).
    The dip renders as a neutral fog '▼ 20% vs last time' (no rust, no
    'delta-down' class, no failure copy); the flat one reads 'steady vs
    last time'. This is the PR's anti-pattern contract at render level.
    """
    dom = _render(rendered_scenarios, "home_cluster_delta_decline.json")
    assert "▼ 20% vs last time" in dom, "declining delta badge missing"
    assert "steady vs last time" in dom, "flat delta badge missing"
    # The dip stays neutral: fog text, not the rust/failure treatment.
    assert "delta-down" not in dom, "declining delta must not use the rust delta-down class"
    assert "var(--rust)" not in dom, "no rust styling anywhere in a declining session row"


def test_home_hero_combined_take_and_eased_trend(
    rendered_scenarios: dict[str, str],
) -> None:
    """The hero renders BOTH sentences, and the trend clause's 'eased' arm.

    home_hero_trend_take.json seeds an analyzed take inside the band plus
    three practice sessions descending toward the band from above. The
    subline keeps the take relation AND appends the trend clause, which
    takes the rising=false arm: 'eased 32 Hz toward your band over 2 weeks'
    (a drop toward the band is progress, not decline).
    """
    dom = _render(rendered_scenarios, "home_hero_trend_take.json")
    assert "Your latest take came in at" in dom, "take sentence missing"
    assert "inside your target band" in dom, "take relation missing"
    assert "Your practice medians have" in dom, "trend clause missing"
    assert "eased 32 Hz" in dom, "descending-toward-band trend should read 'eased'"
    assert "toward your band over 2 weeks" in dom, "trend span phrasing wrong/missing"


def test_home_progress_chart_overlays_a_practice_series(
    rendered_scenarios: dict[str, str],
) -> None:
    """progress_chart draws a second, azure practice series with a legend.

    home_progress_practice.json seeds two analyzed sessions (so the chart
    renders) plus practice records. buildTrendChart overlays the per-cluster
    practice medians as a dashed azure line and labels both series in a
    legend. Pins the two-series path (a regression that dropped the practice
    overlay would still render the analyzed line, so assert the overlay's
    distinctive marks: the dashed practice stroke and the legend labels).
    """
    dom = _render(rendered_scenarios, "home_progress_practice.json")
    assert 'data-block="progress_chart"' in dom, "progress chart block missing"
    # The practice series is a dashed azure line — its dasharray is distinctive.
    assert 'stroke-dasharray="2 4"' in dom, "practice series line did not render"
    assert 'fill="var(--azure)"' in dom, "practice series points did not render in azure"
    # The legend labels both series.
    assert ">Analyzed<" in dom, "chart legend missing the Analyzed entry"
    assert ">Practice<" in dom, "chart legend missing the Practice entry"


def test_home_resonance_trend_plots_no_live_practice_series(
    rendered_scenarios: dict[str, str],
) -> None:
    """On the Resonance channel the chart plots only the analyzed sessions:
    practice takes carry a live median dispersion inside the resonance band,
    but live dispersion is not comparable to the analyzed series or its band,
    so no practice line, points or legend render and the subtitle counts only
    the analyzed recordings."""
    dom = _render(rendered_scenarios, "home_progress_resonance.json")
    assert 'data-block="progress_chart"' in dom, "progress chart block missing"
    assert re.search(r'aria-pressed="true"[^>]*title="Plot resonance', dom), (
        "chart is not on the Resonance channel"
    )
    assert 'stroke-dasharray="2 4"' not in dom, "a practice line was drawn"
    assert 'fill="var(--azure)"' not in dom, "practice points were drawn"
    assert ">Practice<" not in dom, "the legend names a practice series"
    assert "Across your last 2 analyzed recordings \u00b7 shaded band" in dom


def test_home_progress_chart_renders_optional_self_similarity_series(
    rendered_scenarios: dict[str, str],
) -> None:
    """The optional similarity toggle is descriptive and self-referential.

    The scenario clicks the toggle after boot, so the chart must switch away
    from pitch, render the validated cosine series, omit target-band shading,
    and state plainly that likeness is not a gender score.
    """
    dom = _render(rendered_scenarios, "home_similarity.json")
    assert 'title="Plot similarity to your own saved voice"' in dom
    assert "Voice similarity over time" in dom
    assert 'aria-label="Voice similarity trend"' in dom
    assert "similarity to your earliest compatible saved voice (“baseline.wav”)" in dom
    assert "higher means more alike" in dom
    assert "not a gender score" in dom
    assert 'fill="var(--mint)"' not in dom, "similarity must not render a target band"
    assert ">Analyzed<" not in dom, "single similarity series needs no analyzed/practice legend"


def test_home_standing_strip_honors_vtl_cm_resonance_unit(
    rendered_scenarios: dict[str, str],
) -> None:
    """The resonance channel converts to VTL cm and inverts the delta sign.

    home_vtl_cm.json seeds display.resonance_unit = vtl_cm and two sessions
    whose formant_dispersion RISES 1200 -> 1250 Hz (a +50 Hz session delta).
    channelDisplay routes the resonance cell through vaSettingsLogic, so the
    rendered cell must show:
      (a) the value in cm: 17500/1250 = 14.0 cm;
      (b) the target band with endpoints SWAPPED so low <= high still holds
          (Hz 1175-1300 -> cm 13.5-14.9);
      (c) the RISING Hz delta as a FALLING cm delta — the down badge '▼ 0.6 cm'
          (a rising raw value showing a down badge only happens under the
          axis inversion, so this pins the delta-sign flip specifically);
      (d) an LED meter still fed the RAW Hz value/band — its band segments only
          exist if the meter got the Hz band 1175-1300 (inside its 950-1350
          span), never the cm band 13.5-14.9 (outside it).
    """
    dom = _render(rendered_scenarios, "home_vtl_cm.json")
    assert 'data-block="standing_strip"' in dom, "standing strip block missing"

    # Scope every assertion to the resonance cell: from its label to the next
    # channel's label (Expressiveness), so a stray "14.0"/"cm"/"seg band" from
    # another channel can't satisfy the check.
    start = dom.index("formant disp.")
    end = dom.index("Expressiveness", start)
    cell = dom[start:end]

    # (a) value in cm.
    assert ">14.0<" in cell, "resonance value did not render as 14.0 cm"
    assert ">cm<" in cell, "resonance cell did not render the cm unit"
    # (b) target band, endpoints swapped so low <= high. The rendered band text
    # uses an en dash (U+2013) between the numbers, so the literal must too.
    assert "13.5–14.9 cm" in cell, "band did not swap+convert to cm (13.5-14.9)"  # noqa: RUF001
    # (c) rising Hz -> falling cm: the down badge.
    assert "▼ 0.6 cm" in cell, "a +50 Hz delta did not render as a falling cm delta"
    assert "▲" not in cell, "the resonance delta must fall (down badge), not rise, under vtl_cm"
    # (d) the LED meter stays on the raw Hz scale — band segments prove it got
    # the Hz band (the cm band 13.5-14.9 sits outside the meter's 950-1350 span,
    # so a converted band would yield zero 'seg band' here).
    assert "seg band" in cell, "the LED meter lost its band — it was fed cm, not raw Hz"


def test_home_waits_for_delayed_vtl_preferences_before_content_paint(
    rendered_scenarios: dict[str, str],
) -> None:
    """Preference timeout shows recovery UI without revealing default content.

    The harness fires both the four-second data callback and the ten-second
    preference diagnostic while preferences remain pending. It fails internally
    if Home paints content instead of a recoverable gated error. After persisted
    vtl_cm resolves, this pins the first content DOM to centimetres.
    """
    dom = _render(rendered_scenarios, "home_delayed_vtl_prefs.json")
    start = dom.index("formant disp.")
    end = dom.index("Expressiveness", start)
    cell = dom[start:end]
    assert ">14.0<" in cell
    assert ">cm<" in cell
    assert ">1250<" not in cell


def _strip_band_segments(dom: str) -> dict[str, int]:
    """Count the in-band LED segments of each standing-strip meter, by label."""
    start = dom.index('data-block="standing_strip"')
    strip = dom[start : dom.index("data-block=", start + 1)]
    labels = ["Median pitch", "Resonance · formant disp.", "Expressiveness"]
    bounds = [strip.index(">" + label + "<") for label in labels] + [len(strip)]
    return {
        label: strip[bounds[i] : bounds[i + 1]].count("seg band")
        for i, label in enumerate(labels)
    }


def test_home_meters_widen_to_show_bands_outside_the_display_span(
    rendered_scenarios: dict[str, str],
) -> None:
    """A pitch band edited below the meter's 90 Hz floor and an expressiveness
    band above its 8 ST ceiling both stay visible: each meter widens its scale
    rather than clipping the band off the edge."""
    bands = _strip_band_segments(_render(rendered_scenarios, "home_meter_bands_outside_span.json"))
    assert bands["Median pitch"] > 0
    assert bands["Expressiveness"] > 0


def test_home_meter_shows_no_band_for_an_explicitly_unset_target(
    rendered_scenarios: dict[str, str],
) -> None:
    """A served target of null means no band is configured; the expressiveness
    meter must not fall back to its legacy 3-6 ST band. The other meters keep
    their served bands."""
    bands = _strip_band_segments(_render(rendered_scenarios, "home_meter_null_band.json"))
    assert bands["Expressiveness"] == 0
    assert bands["Median pitch"] > 0
    assert bands["Resonance · formant disp."] > 0


def test_home_only_the_newest_overlapping_refresh_paints(
    rendered_scenarios: dict[str, str],
) -> None:
    """Of two overlapping reloads, the older one finishing first does not
    repaint Home (the harness checks the content node is unchanged); the
    newer one paints once, with the rows both fetched."""
    dom = _render(rendered_scenarios, "home_overlapping_refreshes.json")
    assert dom.count('class="row-rec') == 3
    assert "new.wav" in dom
    assert "New humming" in dom


def test_home_show_all_expander_reveals_every_row(rendered_scenarios: dict[str, str]) -> None:
    """Clicking "Show all N recordings" renders the whole stream and turns the
    expander into "Show fewer"."""
    dom = _render(rendered_scenarios, "home_capped_show_all.json")
    assert dom.count('class="row-rec') == _merged_entry_count("home_capped_show_all.json")
    assert "Show fewer" in dom
    assert "oldest-session.wav" in dom


def test_home_revisit_reopens_the_capped_list(rendered_scenarios: dict[str, str]) -> None:
    """After expanding the full list, leaving Home and coming back reopens it
    capped."""
    dom = _render(rendered_scenarios, "home_capped_show_all_revisit.json")
    total = _merged_entry_count("home_capped_show_all_revisit.json")
    assert dom.count('class="row-rec') == ACTIVITY_CAP
    assert f"Show all {total} recordings" in dom


def test_home_revisit_reopens_clusters_collapsed(rendered_scenarios: dict[str, str]) -> None:
    """After expanding a practice cluster, leaving Home and coming back
    reopens it collapsed (the same two rows as home_clustered.json)."""
    dom = _render(rendered_scenarios, "home_clustered_revisit.json")
    assert dom.count('class="row-rec') == 2
    assert 'aria-expanded="true"' not in dom


def test_home_unlinked_practice_rows_offer_no_open_action(
    rendered_scenarios: dict[str, str],
) -> None:
    """Practice takes without a saved analysis render no Open in Studio
    button."""
    dom = _render(rendered_scenarios, "home_clustered_expanded.json")
    assert "Open in Studio" not in dom


def test_home_linked_practice_open_navigates_to_studio(
    rendered_scenarios: dict[str, str],
) -> None:
    """Clicking a linked practice row's Open in Studio leaves Home for the
    Studio route, which hides the Home view."""
    dom = _render(rendered_scenarios, "home_linked_open.json")
    assert dom.startswith('<div class="hidden" id="home-view">')


def test_home_reload_refreshes_sessions_and_practice_together(
    rendered_scenarios: dict[str, str],
) -> None:
    """A reload that brings both a practice record's new session link and the
    session itself shows one linked practice row with Open in Studio, so
    reload must refresh both lists."""
    dom = _render(rendered_scenarios, "home_reload_links_practice.json")
    assert dom.count('class="row-rec') == 1
    assert "Linked humming" in dom
    assert "Open in Studio" in dom


def test_home_practice_row_without_exercise_reads_free_practice(
    rendered_scenarios: dict[str, str],
) -> None:
    """A practice record with no exercise name is labelled "Free practice",
    on the row and on its delete button."""
    dom = _render(rendered_scenarios, "home_free_practice.json")
    assert dom.count('class="row-rec') == 1
    assert ">Free practice<" in dom
    assert 'aria-label="Delete Free practice"' in dom


def test_home_hero_offers_hear_your_progress_for_a_distant_pair(
    rendered_scenarios: dict[str, str],
) -> None:
    """Two analyzed sessions far enough apart earn a hero link to Studio's
    compare of the earliest and latest take; a single session gets none."""
    dom = _render(rendered_scenarios, "home_hear_progress.json")
    assert "Hear your progress" in dom
    assert 'href="#analyze/early/vs/late"' in dom
    assert "Hear your progress" not in _render(rendered_scenarios, "home_linked.json")


def _gender_pill(dom: str) -> str:
    match = re.search(r"Gender coding · (on|off)", dom)
    assert match, "gender-coding pill has no resolved state"
    return match.group(1)


def test_home_gender_pill_reads_this_pages_override(rendered_scenarios: dict[str, str]) -> None:
    """A saved Home override (off) wins over the global default (on)."""
    dom = _render(rendered_scenarios, "home_gender_coding_page_override.json")
    assert _gender_pill(dom) == "off"
    assert _gender_pill(_render(rendered_scenarios, "home_populated.json")) == "on"


def test_home_gender_pill_claims_no_state_until_the_setting_is_known(
    rendered_scenarios: dict[str, str],
) -> None:
    """When the gender-coding setting could not be read, the pill says
    neither on nor off."""
    dom = _render(rendered_scenarios, "home_gender_coding_unknown.json")
    assert "Gender coding · on" not in dom
    assert "Gender coding · off" not in dom
    assert 'aria-label="Gender coding on this page"' in dom


def test_home_revisit_reads_the_gender_coding_setting_again(
    rendered_scenarios: dict[str, str],
) -> None:
    """After a failed first read, leaving Home and coming back reads the
    setting again and the pill shows it."""
    dom = _render(rendered_scenarios, "home_gender_coding_revisit.json")
    assert "Gender coding · off" in dom


def test_home_gender_pill_click_saves_an_override(rendered_scenarios: dict[str, str]) -> None:
    """Clicking the pill saves an override for Home (the harness answers the
    PATCH) and the pill reads the new state."""
    assert _gender_pill(_render(rendered_scenarios, "home_gender_coding_toggle.json")) == "off"


def test_home_gender_pill_reverts_when_the_save_fails(rendered_scenarios: dict[str, str]) -> None:
    """A refused override save logs the failure and the pill returns to its
    previous state."""
    dom = _render(rendered_scenarios, "home_gender_coding_toggle_failure.json")
    assert _gender_pill(dom) == "on"


def test_home_revisit_with_unchanged_data_keeps_the_painted_content(
    rendered_scenarios: dict[str, str],
) -> None:
    """Leaving Home and coming back with nothing changed does not rebuild the
    surface (the harness checks the content node is the same one)."""
    dom = _render(rendered_scenarios, "home_revisit_unchanged.json")
    assert "Linked humming" in dom


def test_home_revisit_repaints_after_a_resonance_unit_change(
    rendered_scenarios: dict[str, str],
) -> None:
    """Switching the resonance unit to cm in Settings while away makes the
    returning Home repaint (the harness checks it did) with cm values."""
    dom = _render(rendered_scenarios, "home_revisit_after_unit_change.json")
    start = dom.index("formant disp.")
    cell = dom[start : dom.index("Expressiveness", start)]
    assert ">14.0<" in cell
    assert ">cm<" in cell


def test_home_shows_only_a_loading_state_until_preferences_answer(
    rendered_scenarios: dict[str, str],
) -> None:
    """Until the preferences read answers, Home shows the outline of its
    sections as a labelled, busy loading status, and none of its content."""
    dom = _render(rendered_scenarios, "home_loading.json")
    assert 'aria-label="Loading your progress"' in dom
    assert 'role="status"' in dom
    assert 'aria-busy="true"' in dom
    assert "data-block=" not in dom


def test_home_view_is_marked_settled_after_the_first_paint(
    rendered_scenarios: dict[str, str],
) -> None:
    """Once the entrance animation has had time to play, Home marks its view
    settled (the stylesheet then skips the entrance on later repaints); right
    after the first paint it is not yet settled."""
    assert _render(rendered_scenarios, "home_settled.json").startswith(
        '<div class="settled" id="home-view">'
    )
    assert _render(rendered_scenarios, "home_linked.json").startswith(
        '<div class="" id="home-view">'
    )


def test_home_practice_take_with_a_running_analysis_reads_analyzing(
    rendered_scenarios: dict[str, str],
) -> None:
    """A practice take whose analysis job is still running shows an Analyzing
    pill and counts in the header, instead of silently lacking Open in
    Studio."""
    dom = _render(rendered_scenarios, "home_practice_analyzing.json")
    assert "1 analyzing" in dom
    assert dom.count("pill-analyzing") == 1
    assert "Open in Studio" not in dom


def test_home_practice_take_with_an_unknown_job_renders_plainly(
    rendered_scenarios: dict[str, str],
) -> None:
    """A practice take whose job the server no longer knows renders without
    an Analyzing pill and adds nothing to the header count."""
    dom = _render(rendered_scenarios, "home_practice_analysis_gone.json")
    assert "0 analyzing" in dom
    assert "pill-analyzing" not in dom
    assert "Pending humming" in dom


def test_home_practice_take_links_up_when_its_analysis_finishes(
    rendered_scenarios: dict[str, str],
) -> None:
    """When the followed job reports done, Home reloads both lists and the
    practice row links to its new session."""
    dom = _render(rendered_scenarios, "home_practice_analysis_done.json")
    assert "0 analyzing" in dom
    assert dom.count('class="row-rec') == 1
    assert "Open in Studio" in dom


def test_home_practice_analysis_is_probed_again_after_a_lost_stream(
    rendered_scenarios: dict[str, str],
) -> None:
    """A job stream that drops past its reconnect limit does not freeze the
    row: the next reload probes the job again and shows it Analyzing."""
    dom = _render(rendered_scenarios, "home_practice_analysis_reconnect.json")
    assert "1 analyzing" in dom
    assert dom.count("pill-analyzing") == 1


def test_home_repaints_an_analysis_state_change_made_during_a_reload(
    rendered_scenarios: dict[str, str],
) -> None:
    """An Analyzing state cleared while a reload holds back repaints still
    reaches the screen when the reload finishes, even though neither list
    changed."""
    dom = _render(rendered_scenarios, "home_practice_analysis_lost_during_reload.json")
    assert "0 analyzing" in dom
    assert "pill-analyzing" not in dom


def test_home_deleting_an_analyzing_practice_take_closes_its_job_stream(
    rendered_scenarios: dict[str, str],
) -> None:
    """Deleting a practice take whose analysis Home follows closes that job
    stream (the harness fails the scenario if it is still open) and removes
    the row."""
    dom = _render(rendered_scenarios, "home_practice_analysis_deleted.json")
    assert "Pending humming" not in dom
    assert "0 analyzing" in dom


def test_home_upload_progress_updates_its_row_without_a_full_repaint(
    rendered_scenarios: dict[str, str],
) -> None:
    """A progress frame for an uploaded file moves that row's bar and label;
    the rest of Home is not rebuilt (the harness checks the content node is
    unchanged)."""
    dom = _render(rendered_scenarios, "home_upload_progress.json")
    start = dom.index('data-inflight="job-up"')
    row = dom[start : dom.index("</aside>", start)]
    assert "take.wav" in row
    assert "extracting formants" in row
    assert "width: 22%;" in row


# ── Home: failed fetches and row deletes ──────────────────────────────────


def test_home_similarity_trajectory_failure_keeps_the_session_list(
    rendered_scenarios: dict[str, str],
) -> None:
    """The similarity trajectory is an optional enrichment; a 500 from it is
    logged (the harness requires the warning) and the recordings still paint."""
    dom = _render(rendered_scenarios, "home_similarity_failure.json")
    assert dom.count('class="row-rec') == 1
    assert "still-listed.wav" in dom


def test_home_practice_refresh_failure_keeps_cached_rows(
    rendered_scenarios: dict[str, str],
) -> None:
    """A reload whose practice-records fetch fails keeps the saved practice
    rows on screen instead of replacing them with an empty list."""
    dom = _render(rendered_scenarios, "home_practice_refresh_failure.json")
    assert dom.count('class="row-rec') == 1
    assert "Kept humming" in dom


def test_home_confirmed_recording_delete_removes_the_row_despite_failed_refresh(
    rendered_scenarios: dict[str, str],
) -> None:
    """A server-confirmed delete drops the row before the reconciling refresh,
    so a refresh that fails cannot leave the deleted row on screen (#347)."""
    dom = _render(rendered_scenarios, "home_delete_session.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom
    assert "Couldn't delete" not in dom


def test_home_recording_delete_of_an_already_gone_session_succeeds(
    rendered_scenarios: dict[str, str],
) -> None:
    """A 404 on the recording delete means the session is already gone: the
    row leaves and no failure is shown."""
    dom = _render(rendered_scenarios, "home_delete_session_404.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom
    assert "Couldn't delete" not in dom


def test_home_failed_recording_delete_keeps_the_row_and_shows_the_error(
    rendered_scenarios: dict[str, str],
) -> None:
    """A refused delete leaves the row in place and says so on the page, not
    only in the console."""
    dom = _render(rendered_scenarios, "home_delete_session_failure.json")
    assert "gone.wav" in dom
    assert "Couldn't delete the recording" in dom


def test_home_delete_during_a_reload_removes_the_row_at_once(
    rendered_scenarios: dict[str, str],
) -> None:
    """A delete confirmed while a reload is still waiting on the session list
    takes the row off the page straight away; no later repaint is needed
    (#623)."""
    dom = _render(rendered_scenarios, "home_delete_during_refresh.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom


def test_home_delete_failure_during_a_reload_shows_the_error(
    rendered_scenarios: dict[str, str],
) -> None:
    """A delete refused while a reload is in flight shows its error on the
    page, and the reload finishing with unchanged lists keeps it there."""
    dom = _render(rendered_scenarios, "home_delete_failure_during_refresh.json")
    assert "gone.wav" in dom
    assert "Couldn't delete the recording" in dom


def test_home_linked_practice_delete_removes_record_and_session(
    rendered_scenarios: dict[str, str],
) -> None:
    """Deleting a linked practice row deletes the record, then its session
    (the harness answers both DELETEs), and neither the practice row nor the
    bare session row remains, even though the reconciling refresh fails."""
    dom = _render(rendered_scenarios, "home_delete_practice_linked.json")
    assert "Linked humming" not in dom
    assert "linked-take.wav" not in dom
    assert dom.count('class="row-rec') == 1


def test_home_practice_delete_hides_internal_errors_behind_its_own_copy(
    rendered_scenarios: dict[str, str],
) -> None:
    """When something after a confirmed practice delete throws, Home shows
    its own delete copy and never the internal error text."""
    dom = _render(rendered_scenarios, "home_delete_practice_internal_error.json")
    assert "Couldn't delete the practice entry — try again." in dom
    assert "internal rail detail" not in dom
    assert "Linked humming" not in dom


def test_home_partial_practice_delete_resurfaces_the_session_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """When the record delete succeeds but its session delete fails, the
    practice row leaves, the surviving session comes back as its own
    recording row (with its own delete), and the partial failure is shown."""
    dom = _render(rendered_scenarios, "home_delete_practice_partial.json")
    assert "Linked humming" not in dom
    assert "linked-take.wav" in dom
    assert 'aria-label="Delete linked-take.wav"' in dom
    assert "Removed the practice entry, but its full analysis" in dom


def test_home_stale_session_load_cannot_restore_a_deleted_row(
    rendered_scenarios: dict[str, str],
) -> None:
    """A session-list load that was in flight during a delete answers with the
    pre-delete list; the deleted row stays gone, including after a later
    click repaints Home."""
    dom = _render(rendered_scenarios, "home_delete_during_stale_load.json")
    assert "gone.wav" not in dom
    assert "keep.wav" in dom


def test_home_deleting_the_similarity_reference_drops_the_similarity_chart(
    rendered_scenarios: dict[str, str],
) -> None:
    """Deleting the recording the similarity series is measured against
    removes the series, so Home stops offering the Similarity chart (the
    unpruned fixture, home_similarity.json, shows the toggle)."""
    dom = _render(rendered_scenarios, "home_delete_similarity_reference.json")
    assert "baseline.wav" not in dom
    assert 'title="Plot similarity to your own saved voice"' not in dom
    assert 'title="Plot similarity to your own saved voice"' in _render(
        rendered_scenarios, "home_similarity.json"
    )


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
    assert "1:05 practiced · 88% pitch in the target band" in dom, "recap headline wrong"
    # Per-metric stat labels the recap always emits.
    for label in ("median pitch", "formant disp.", "pitch in the target band", "voiced time"):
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
    assert "0:12 practiced · 0% pitch in the target band" in dom, "empty-take headline wrong"
    save = _save_button(dom)
    assert "display: none" in save, "Save button should be hidden for an empty take"
    # With no samples, median pitch is null -> the recap stat renders the
    # em-dash placeholder. Pin it to the median-pitch stat cell specifically
    # (value div immediately followed by its "median pitch" label) so the
    # `medianPitch == null ? "—" : ...` branch is asserted, not just any —.
    assert re.search(
        r"<div[^>]*>—</div>\s*<div[^>]*>median pitch</div>",
        dom,
    ), "empty-take median pitch did not render the em-dash placeholder"
    # Discard stays available so the user can clear the empty recap.
    assert "Discard" in dom, "Discard action missing from the empty recap"


def test_practice_aside_names_the_profile_resonance_band(
    rendered_scenarios: dict[str, str],
) -> None:
    """loadTarget reads the resonance band from GET /api/v1/targets, so the
    aside's resonance row names it — the seeded targets body carries
    1175-1300 Hz — instead of reading "Not targeted"."""
    dom = _render(rendered_scenarios, "practice_summary.json")
    start = dom.index("Resonance target")
    assert ">1175\u20131300 Hz<" in dom[start : start + 300], (
        "the aside did not name the profile's resonance band"
    )


def test_practice_summary_scores_no_resonance_against_the_offline_band(
    rendered_scenarios: dict[str, str],
) -> None:
    """A take with a targeted resonance band and live dispersion samples
    inside it: the recap reports the dispersion median (1230 Hz) but no
    resonance score, while the pitch stats still render."""
    dom = _render(rendered_scenarios, "practice_summary_resonance.json")
    assert 'data-block="summary"' in dom, "summary block missing"
    assert re.search(r"<div[^>]*>1230 Hz</div>\s*<div[^>]*>formant disp\.</div>", dom)
    assert "zone<" not in dom, "the recap scored live resonance against a band"
    assert "resonance in the target band" not in dom, (
        "the recap scored live resonance against a band"
    )
    for label in ("median pitch", "pitch in the target band", "voiced time"):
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


def test_practice_ambiguous_pitch_is_absent_from_recap_scoring(
    rendered_scenarios: dict[str, str],
) -> None:
    """A prior-held reading keeps the live gauge voiced but never enters the
    recap's median or in-band percentage."""
    dom = _render(rendered_scenarios, "practice_pitch_ambiguity.json")

    assert "0:04 practiced · 50% pitch in the target band" in dom
    assert re.search(
        r"<div[^>]*>240 Hz</div>\s*<div[^>]*>median pitch</div>",
        dom,
    ), "ambiguous pitch leaked into the saved-summary median"
    assert "67% pitch in the target band" not in dom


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


def test_home_inflight_progress_patches_the_row_in_place(
    rendered_scenarios: dict[str, str],
) -> None:
    """An SSE progress frame patches its in-flight row's bar + label in place
    (M8) instead of rebuilding the surface.

    The scenario seeds an analyzing upload at 22% plus a failed one, then
    drives a progress mutation through the real patchInflightRow. The harness
    itself asserts the return contract (patched=true for the live row,
    false for the error row — production falls back to a full render there);
    this test asserts the DOM outcome: the bar shows the NEW width and label,
    the old width is gone, and the error row still shows its failure card.
    """
    dom = _render(rendered_scenarios, "home_inflight_patch.json")
    assert 'data-inflight="job-1"' in dom, "the in-flight row lost its patch hook"
    # jsdom normalizes a style-property write to "width: 55%;" (space + colon).
    assert "width: 55%;" in dom, "the progress patch did not move the bar fill"
    assert "width:22%" not in dom and "width: 22%" not in dom, "the pre-patch bar width survived"
    assert "extracting formants" in dom, "the progress patch did not update the label"
    # The failed upload keeps its error card (patch refused, full render owns it).
    assert "broken-take.wav" in dom
    assert "should never paint" not in dom, "an error row must never take a progress patch"


def test_practice_contour_tally_counts_every_packet_in_a_batch(
    rendered_scenarios: dict[str, str],
) -> None:
    """The on-contour tally must count EVERY gate-accepted packet's verdict —
    and ONLY those — even when the packets arrive as one synchronous batch
    that coalesces into a single paint.

    The scenario drives four score frames in one tick (exactly how
    realtime-client fans out a packet_batch). The first voiced frame carries
    a junk octave-doubled miss — the onset garbage the voicing gate refuses —
    so the tally counts the three later verdicts (hit/miss/hit) -> 67%. A
    regression that ingests the gated frame reads 2/4 -> 50%; one that
    tallies in the coalesced paint path (only the latest packet of the
    frame) reads 100% — the M9 undercount.
    """
    dom = _render(rendered_scenarios, "practice_contour_batch.json")
    assert 'data-block="exercise_contour"' in dom, "exercise contour strip missing"
    assert "on contour 67%" in dom, (
        "the contour tally must count every gate-accepted packet in a "
        "coalesced batch (50% means the gated onset miss was ingested; "
        "100% means only the frame's latest packet was tallied)"
    )
    # A DOM write that moved from per-packet into the coalesced renderLive
    # (M9) must still paint: the aside level readout shows the last packet's
    # rms_dbfs (-18 dBFS in this scenario).
    assert "-18.0 dBFS" in dom, "the coalesced renderLive did not paint the level readout"


def test_practice_take_scores_against_the_bands_it_started_with(
    rendered_scenarios: dict[str, str],
) -> None:
    """A targets refresh landing mid-take must not move the scoring band.

    The scenario starts a take under 165-255, switches the live band to
    300-400 after packet 3 (exactly what a resolving loadTarget() does —
    activate() fires one on every revisit), and keeps singing ~200 Hz. All
    scoring reads the frozen pair: the recap headline says 100% pitch in
    band. A regression back to live-band scoring reads the post-switch
    frames out of band (aside 40%) and summarizes against 300-400
    (headline 0%).
    """
    dom = _render(rendered_scenarios, "practice_band_freeze.json")
    assert "100% pitch in the target band" in dom, (
        "the recap must score against the band the take started with, "
        "not the band a mid-take refresh moved to"
    )
    assert "40%" not in dom, (
        "the dwell tally switched scoring bands mid-take (packets after the "
        "refresh were scored against the new live band)"
    )
    # The aside narrates the FROZEN pair too: the refresh's re-render lands
    # mid-take, and a sidebar asserting the new 300-400 band while samples
    # score against 165-255 reads as a scoring bug.
    assert ">165\u2013255 Hz<" in dom, "the aside must keep showing the take's frozen band"
    assert "300\u2013400" not in dom, "the aside leaked the mid-take refreshed band"


def test_practice_bandless_recap_narrates_the_takes_own_provenance(
    rendered_scenarios: dict[str, str],
) -> None:
    """A tracking-only take (explicit target: null) whose targets REFRESH
    fails mid-take: the recap must tell the take's own frozen story — the
    profile targets no band — not the failure that happened after the
    samples were already scored band-less. The headline carries no %, and
    the aside reads 'Not targeted', never 'Couldn't load'."""
    dom = _render(rendered_scenarios, "practice_bandless_recap_provenance.json")
    assert "No pitch band is targeted" in dom, "band-less recap copy missing"
    assert "couldn't be loaded" not in dom, (
        "the recap blamed a load failure that postdates the take's scoring"
    )
    assert "% pitch in the target band" not in dom, "a band-less take must not carry an in-band %"
    assert ">Not targeted<" in dom, "the aside must carry the frozen band-less story"
    assert "Couldn't load" not in dom, "the aside leaked the post-take load failure"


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


def test_practice_guided_session_enters_from_the_transport_pill(
    rendered_scenarios: dict[str, str],
) -> None:
    """A server session_plan renders the 'Today's session' entry pill in the
    transport bar; the scenario clicks it, which swaps the exercise select for
    the compact stepper: stage 1/4 (the warmup) active, four progress pips,
    the plan narrative in the sidebar, and the exit-to-free control. Entering
    also arms the active stage's exercise.
    """
    dom = _render(rendered_scenarios, "practice_guided_ladder.json")
    assert 'data-block="session_plan"' in dom, "session controls block missing"
    assert "Today's session" in dom, "entry pill label missing"
    # The click entered guided mode: the stepper shows the active stage.
    assert "1/4 · Warmup — straw hum" in dom, "stepper label missing the active stage"
    assert dom.count('class="step-pip step-pip-') == 4, "expected four progress pips"
    assert 'class="step-pip step-pip-active"' in dom, "the first pip should be active"
    assert dom.count('class="step-pip step-pip-upcoming"') == 3, "remaining pips upcoming"
    assert 'aria-label="Previous stage"' in dom and 'aria-label="Next stage"' in dom
    # The plan narrative (title + rationale) lands in the sidebar context.
    assert "Bright &amp; steady" in dom or "Bright & steady" in dom, "plan title missing"
    assert "leans brighter" in dom, "plan rationale missing"
    # The warmup stage's meta rides the stepper.
    assert "warmup · 2 min" in dom, "active stage meta missing"
    # The escape hatch is present.
    assert "exit to free practice" in dom, "exit-to-free control missing"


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
    # The selected pill tells the truth: Blind is enacted, so Blind reads
    # pressed — a disabled Guide showing aria-pressed="true" told the user
    # (and their screen reader) the opposite of what the gauges were doing.
    guide_btn = re.search(r"<button[^>]*>Guide</button>", dom)
    blind_btn = re.search(r"<button[^>]*>Blind</button>", dom)
    assert guide_btn and blind_btn, "feedback mode buttons missing"
    assert 'aria-pressed="true"' in blind_btn.group(0), "forced blind must select Blind"
    assert 'aria-pressed="false"' in guide_btn.group(0), "saved Guide must not read pressed"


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
    """Return just the 'Save and analyze' button's opening tag.

    Isolating the button keeps the display:none assertions pinned to the
    Save control specifically (the gauge panel and other nodes also carry
    display styles), so a regression that flips Save's visibility is caught
    without matching an unrelated hidden node.
    """
    match = re.search(r"<button[^>]*>Save and analyze</button>", dom)
    assert match is not None, "Save and analyze button not found in recap"
    return match.group(0)


def _analyzed_trend_path(dom: str) -> str:
    """Return the d attribute of the analyzed-takes trend line."""
    paths = re.findall(r'<path[^>]*d="([^"]+)"[^>]*stroke="var\(--amber-ink\)"', dom)
    assert len(paths) == 1, f"expected one analyzed trend path, found {len(paths)}"
    return paths[0]


def test_trend_disconnects_only_the_metric_whose_method_changed(rendered_scenarios):
    """Takes analysed before and after a resonance method bump: the Resonance
    trend breaks into two labelled segments, the Pitch trend stays one line."""
    pitch = _render(rendered_scenarios, "home_method_change.json")
    resonance = _render(rendered_scenarios, "home_method_change_resonance.json")
    assert _analyzed_trend_path(pitch).count("M") == 1
    assert "measurement corrected" not in pitch
    assert _analyzed_trend_path(resonance).count("M") == 2
    assert "Resonance measurement corrected" in resonance
    assert re.search(r'<svg[^>]*aria-label="[^"]*line is not joined across it', resonance)


def test_exercise_recap_uses_exercise_band_and_adherence(rendered_scenarios):
    html = rendered_scenarios["practice_exercise_saved.json"]
    assert "exercise adherence" in html
    assert "100%" in html


def test_uncalibrated_resonance_recap_has_no_band_score(rendered_scenarios):
    """The take runs with a profile resonance band loaded, so this also pins
    that arming the unscored resonance exercise drops it: the take carries no
    resonance band, no in-band % and no adherence."""
    html = rendered_scenarios["practice_uncalibrated.json"]
    assert "This exercise is not scored" in html
    assert "exercise adherence" not in html
    assert "% live resonance in the target band" not in html


class _BarButtons(HTMLParser):
    """Collect each rendered button's text and whether it sits in the practice bar."""

    _VOID = frozenset(
        {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
    )

    def __init__(self) -> None:
        super().__init__()
        self._stack: list[bool] = []
        self._button: list[str] | None = None
        self._button_in_bar = False
        self.buttons: list[tuple[str, bool]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._VOID:
            return
        classes = (dict(attrs).get("class") or "").split()
        in_bar = "practice-bar" in classes or (bool(self._stack) and self._stack[-1])
        self._stack.append(in_bar)
        if tag == "button":
            self._button, self._button_in_bar = [], in_bar

    def handle_endtag(self, tag: str) -> None:
        if tag in self._VOID:
            return
        self._stack.pop()
        if tag == "button" and self._button is not None:
            self.buttons.append((" ".join("".join(self._button).split()), self._button_in_bar))
            self._button = None

    def handle_data(self, data: str) -> None:
        if self._button is not None:
            self._button.append(data)


def test_practice_transport_renders_inside_the_sticky_bar(rendered_scenarios):
    """One Start/Stop button renders inside the sticky practice bar, so it is
    on screen without scrolling on every viewport."""
    parser = _BarButtons()
    parser.feed(_render(rendered_scenarios, "practice_summary.json"))
    transport = [(name, in_bar) for name, in_bar in parser.buttons if name in ("Start", "Stop")]
    assert transport == [("Start", True)]


class _PrimaryActions(HTMLParser):
    """Collect the text of every shown primary (``btn-amber``) button or link."""

    def __init__(self) -> None:
        super().__init__()
        self._open: list[tuple[str, list[str]]] = []
        self.labels: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        shown = "hidden" not in attr and "display: none" not in (attr.get("style") or "")
        if tag in ("a", "button") and shown and "btn-amber" in (attr.get("class") or "").split():
            self._open.append((tag, []))

    def handle_endtag(self, tag: str) -> None:
        if self._open and self._open[-1][0] == tag:
            self.labels.append(" ".join("".join(self._open.pop()[1]).split()))

    def handle_data(self, data: str) -> None:
        if self._open:
            self._open[-1][1].append(data)


def _primary_actions(dom: str) -> list[str]:
    parser = _PrimaryActions()
    parser.feed(dom)
    return parser.labels


@pytest.mark.parametrize(
    "scenario", ["home_populated.json", "home_linked.json", "home_capped.json"]
)
def test_home_offers_one_primary_action(rendered_scenarios: dict[str, str], scenario: str) -> None:
    """Home's hero Start practice is its one primary action; recording rows'
    Open in Studio and the practice links beside them are secondary."""
    dom = _render(rendered_scenarios, scenario)
    assert "Open in Studio" in dom, "the scenario renders a row action"
    assert _primary_actions(dom) == ["Start practice"]


def test_practice_recap_makes_save_the_only_primary_action(
    rendered_scenarios: dict[str, str],
) -> None:
    """While a take's recap waits for Save or Discard, Save is the one primary
    action; the transport's Start drops to secondary."""
    dom = _render(rendered_scenarios, "practice_summary.json")
    assert _primary_actions(dom) == ["Save and analyze"]


def test_practice_empty_recap_makes_discard_the_primary_action(
    rendered_scenarios: dict[str, str],
) -> None:
    """A take with no voiced audio hides Save, so Discard, the recap's only
    way on, is its one primary action."""
    dom = _render(rendered_scenarios, "practice_summary_empty.json")
    assert _primary_actions(dom) == ["Discard"]
