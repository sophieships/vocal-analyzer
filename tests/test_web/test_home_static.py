"""Static wiring coverage for the Home surface (home.js).

home.js is DOM-heavy, so (like test_practice_static.py) these tests pin the
contract-critical wiring as source assertions; the pure ordering/threshold
math lives in home-math.js and is node-tested in test_home_math_js.py.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_home_practice_fetch_fails_loudly_and_keeps_cached_rows() -> None:
    """A 5xx from the practice-records fetch must hit the catch (the old !ok
    branch silently replaced already-rendered rows with []), and the catch
    must keep the cached list — Practice's save confirmation promises
    "View it on Home", so saved sessions can't blink out on a hiccup."""
    source = (STATIC_DIR / "home.js").read_text()

    assert 'throw new Error("practice records fetch failed (" + resp.status + ")")' in source
    assert "keeping the cached list" in source
    # The old swallow-and-blank idiom must not come back.
    assert "resp.ok ? resp.json() : { items: [] }" not in source


def test_home_recordings_renders_the_merged_activity_stream() -> None:
    """The merged list is the only surface saved practice appears on (the
    recent_practice block is retired), so the wiring from state to the
    node-tested merge (home-math.js mergedActivity) and on to practiceRow
    must hold — a renamed key or dropped branch would silently hide every
    saved session. The ordering itself is covered in test_home_math_js.py."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "M.mergedActivity(ctx.state.sessions, ctx.state.practiceRecords)" in source
    assert "practiceRow(entry.item, entry.sessionId)" in source
    # Practice rows keep their metadata and read as practice, not recordings.
    assert 'rec.exercise || "Free practice"' in source
    assert 'text: "Practice"' in source


def test_home_rows_delete_in_place() -> None:
    """Both activity row types carry a delete: recording rows DELETE the
    session; practice rows DELETE the record and then the linked session
    (one user-visible take, one delete). Failures surface in the list
    header, not just the console."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "function deleteSessionRow(" in source
    assert "function deletePracticeRow(" in source
    assert '"Delete this practice entry and its full analysis?"' in source
    # Both row builders render the affordance.
    assert source.count("deleteRowButton(") >= 3  # definition + two call sites
    # A failed delete must be visible on the page, not only in the console.
    assert "state.deleteError" in source
    assert "Couldn't delete the recording" in source
    # 404 is success for a delete; anything else non-ok is an error.
    assert source.count("resp.status !== 404") >= 2

    # The two-step chain (record, then linked session) lives inside
    # deletePracticeRow, and a partial failure must blame the right half —
    # the record is already gone, so "couldn't delete the entry" is a lie.
    start = source.index("function deletePracticeRow")
    chain = source[start : source.index("function practiceRow")]
    assert 'fetch(api.deletePracticeRecord(rec.id), { method: "DELETE" })' in chain
    assert "fetch(api.deleteSession(sessionId)" in chain
    assert "recordDeleted = true;" in chain
    assert "Removed the practice entry, but its full analysis couldn't be deleted" in chain
    # The catch refreshes both lists so the stale merged row clears at once.
    assert chain.count("loadSessions()") == 2 and chain.count("loadPractice()") == 2


def test_home_gender_coding_pill_reads_the_saved_setting() -> None:
    """The pill used to be a static always-green link — it claimed gender
    coding was on regardless of Settings. It must load config.toml's
    show_classification and render the actual state (and stay neutral until
    the config has loaded, instead of asserting a state it can't know)."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "fetch(api.getConfig())" in source
    assert "state.genderCoding = cfg.show_classification !== false" in source
    assert 'ctx.state.genderCoding === false ? " off" : ""' in source
    assert '"Gender coding · " + (ctx.state.genderCoding ? "on" : "off")' in source
    # Activation must actually refresh it, or a Settings round trip goes stale.
    assert "loadDisplayConfig()" in source


def test_home_linked_practice_rows_open_in_studio() -> None:
    """A practice take that saved a full analysis opens in Studio from its
    own row (mergedActivity folds the bare session row away); unlinked rows
    render no dead Open button."""
    source = (STATIC_DIR / "home.js").read_text()

    start = source.index("function practiceRow")
    practice_fn = source[start : source.index("function inflightRow")]
    assert "var open = !sessionId ? null :" in practice_fn
    assert 'text: "Open in Studio"' in practice_fn
    assert "window.VocalAnalyzerApp.openSession(sessionId)" in practice_fn


def test_home_activity_stream_is_capped_with_an_expander() -> None:
    """Dozens of saved practice takes must not bury real recordings: the merged
    stream renders at most ACTIVITY_CAP rows by default, with an explicit
    "Show all N recordings" expander that flips a transient per-visit flag
    (reset on every activation so Home always opens compact)."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "var ACTIVITY_CAP = 6" in source
    assert "entries.slice(0, ACTIVITY_CAP)" in source
    assert '"Show all " + total + " recordings' in source
    assert "state.showAllActivity = !state.showAllActivity" in source
    # The reset must live in activate() so every visit re-opens compact.
    activate_body = source[
        source.index("function activate()") : source.index("function isHomeActive()")
    ]
    assert "state.showAllActivity = false" in activate_body


def test_home_paints_a_skeleton_before_the_first_load() -> None:
    """Home renders from cache the instant activate() runs — before GET
    /sessions resolves, that cache is empty, so the metric blocks would paint
    "—" everywhere and then flip to real numbers a beat later (the reported
    "everything is N/A, then data appears" flash). render() must instead paint
    a loading skeleton until state.loaded, then the real layout: one calm
    transition, no value flash. The gate keys on state.loaded (set only by the
    sessions fetch), and the skeleton is decorative (aria-hidden) and built from
    inline tokens so it can't depend on a tree-shaken utility class."""
    source = (STATIC_DIR / "home.js").read_text()

    render_body = source[source.index("function render()") : source.index("function homeCap()")]
    # The skeleton branch sits before the real layout render and gates on the
    # data flag, not on editing.
    assert "if (!state.loaded) { renderSkeleton(" in render_body
    assert render_body.index("renderSkeleton(") < render_body.index("D.renderLayout(")

    assert "function renderSkeleton(" in source
    assert '"aria-hidden": "true"' in source
    assert "var(--line)" in source  # token-built placeholder, no utility classes


def test_default_home_layout_includes_the_practice_loop_blocks() -> None:
    """The default layout must carry suggested_focus (the "Suggested focus →
    Practice this" loop, which was registered but reachable only via a manual
    Customize add) and the new this_month stats block."""
    source = (STATIC_DIR / "home.js").read_text()
    layout_start = source.index("var DEFAULT_HOME_LAYOUT")
    layout = source[layout_start : source.index("];", layout_start)]

    assert 'type: "suggested_focus"' in layout
    assert 'type: "this_month"' in layout
