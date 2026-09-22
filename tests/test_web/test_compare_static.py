"""Static wiring coverage for Studio A/B compare (compare.js + app.js).

The DOM render + pure math are covered by test_compare_dom.py and
test_compare_logic_js.py; these source assertions pin the contract-critical
wiring that regresses silently: the additive mount, the fraction-preserving
switch, the deep-link routing, and the delete-half-of-compare guard.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_compare_view_is_additive_dom() -> None:
    """The compare view must mount as its own section inside the Studio main
    column — never a rewrite of the single-session detail pane — so the golden
    DOM snapshot of that render is unaffected."""
    source = Path("web/app/studio/compare.ts").read_text()

    assert 'document.getElementById("dashboard-main")' in source
    assert "main.insertBefore(host, main.firstChild)" in source
    assert 'attrs: { id: "studio-compare"' in source


def test_ab_switch_preserves_position_fraction() -> None:
    """Switching takes must seek the other take to the same position fraction
    (hearing the same *moment* in both takes is the point) and resume only if
    the current take was playing."""
    source = Path("web/app/studio/compare.ts").read_text()

    assert "function switchTo(key: TakeKey)" in source
    assert "frac = cur.currentTime / cur.duration" in source
    assert "next.currentTime = frac * next.duration" in source
    assert "if (wasPlaying) playActive()" in source
    # Two audio elements, exactly one active at a time.
    assert 'buildAudio(model, "a")' in source
    assert 'buildAudio(model, "b")' in source


def test_app_routes_the_compare_deep_link() -> None:
    """#analyze/<a>/vs/<b> opens compare; a plain #analyze/<id> still loads a
    single session (parseCompareArg returns null for it)."""
    source = (STATIC_DIR / "app.js").read_text()

    assert "window.vaCompareLogic.parseCompareArg(arg)" in source
    assert "openCompare(cmp.aId, cmp.bId)" in source
    # The single-session path is preserved for non-compare args.
    assert "if (arg !== currentSessionId) {" in source
    assert "loadSession(arg);" in source


def test_compare_exit_invalidates_only_a_real_compare_teardown() -> None:
    """exitCompare bumps the shared load generation only when a compare was
    actually active: an unconditional bump also cancelled unrelated in-flight
    single-session/job loads on every bare route change. openCompare claims
    its own generation, so a new compare still supersedes any pending load."""
    source = (STATIC_DIR / "app.js").read_text()
    exit_compare = source[
        source.index("function exitCompare()") : source.index("async function openCompare")
    ]
    open_compare = source[
        source.index("async function openCompare") : source.index("window.VocalAnalyzerApp")
    ]

    bump = exit_compare.index("window.__studioLoadGeneration = (window.__studioLoadGeneration")
    assert exit_compare.index("if (wasActive)") < bump
    assert "const loadToken = (window.__studioLoadGeneration || 0) + 1;" in open_compare
    assert "window.__studioLoadGeneration = loadToken;" in open_compare
    assert "if (loadToken !== window.__studioLoadGeneration) return; // superseded" in open_compare

    # Re-asserting the already-open session (rail A -> B -> A before B's
    # fetch resolves) must cancel the in-flight load: applyRoute skips the
    # re-load when arg === currentSessionId, so its else-branch owns the bump.
    apply_route = source[source.index("function applyRoute") : source.index("function exitCompare")]
    same_session = apply_route.index("if (arg !== currentSessionId)")
    else_bump = apply_route.index(
        "window.__studioLoadGeneration = (window.__studioLoadGeneration || 0) + 1;",
        same_session,
    )
    assert else_bump > same_session


def test_deleting_a_compare_half_does_not_error_the_surface() -> None:
    """Deleting a session that is half of an open compare must tear the view
    down, restore the library default, and drop the dangling deep link — not
    leave a broken compare pane."""
    source = (STATIC_DIR / "app.js").read_text()

    assert "window.VocalAnalyzerStudioCompare.involves(sessionId)" in source
    assert "exitCompare();" in source
    # Leaving any bare/other route tears compare down too.
    assert "const toreDown = exitCompare();" in source


def test_compare_model_carries_full_timeline_context() -> None:
    """The compare renderer receives stored contour/range data from the same
    session fetch as its headlines; it must not launch a second request."""
    source = (STATIC_DIR / "app.js").read_text()

    assert "timeline: result.timeline || null" in source
    assert "ranges: result.ranges || null" in source
