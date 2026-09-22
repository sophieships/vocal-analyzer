"""Static wiring coverage for the Home surface (home.js).

home.js is DOM-heavy, so (like test_practice_static.py) these tests pin the
contract-critical wiring as source assertions; the pure ordering/threshold
math lives in home-math.js and is node-tested in test_home_math_js.py.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("web/app")





def test_home_hero_hear_progress_entry_is_gated() -> None:
    """The "Hear your progress" hero entry is a deep link into Studio's A/B
    compare, shown only when home-math.compareEligible earns it (>=2 analyzed
    sessions >=14 days apart) — hearProgressButton returns null otherwise so it
    stays hidden."""
    source = (STATIC_DIR / "home.ts").read_text()

    assert "function hearProgressButton(ctx: HomeContext)" in source
    assert "M.compareEligible(ctx.state.sessions)" in source
    assert "if (!pair) return null;" in source
    assert "Hear your progress" in source
    # The button is placed in the hero action group.
    assert "hearProgressButton(ctx)," in source




def test_home_gender_coding_pill_is_a_toggle_reading_the_resolver() -> None:
    """The pill is a real switch now: it reads the effective per-surface flag
    from the shared resolver (override → global config), stays neutral until
    that resolves, and clicking pins this page's exception — it used to be a
    link to Settings styled like a toggle."""
    source = (STATIC_DIR / "home.ts").read_text()

    assert 'state.genderCoding = G.effective("home")' in source
    assert 'G.setSurface("home", state.genderCoding ? "off" : "on")' in source
    assert 'ctx.state.genderCoding === false ? " off" : ""' in source
    assert '"Gender coding · " + (ctx.state.genderCoding ? "on" : "off")' in source
    assert 'on: { click: toggleGenderCoding }' in source
    # Activation must actually refresh it, or a Settings round trip goes stale.
    assert "loadDisplayConfig()" in source
    # And prefs changes (a toggle here or a Settings global flip) repaint live.
    assert "genderPrefs.subscribe(onPrefsChange)" in source




def test_home_holds_one_loader_until_data_is_ready() -> None:
    """Home renders from cache the instant activate() runs — before the boot
    fetches resolve, that cache is empty. Rather than paint an empty/"—" pass
    (or a content-shaped skeleton, which read as a finished page that then
    "reloaded"), render() holds a single loader until state.ready, then paints
    the real content once. The gate keys on state.ready, which activate() flips
    only after prefs and the other boot fetches settle. A preference failure or
    timeout keeps content gated and offers a full-page retry, so saved units can
    never first-paint as defaults. A warm revisit paints immediately, no gate."""
    source = (STATIC_DIR / "home.ts").read_text()

    render_body = source[
        source.index("function render()") : source.index("function homeHasContent()")
    ]
    assert "if (!state.ready) { renderLoader(" in render_body
    assert render_body.index("renderLoader(") < render_body.index("registry.renderLayout(")
    # render() is suppressible so a revisit refresh doesn't repaint per fetch.
    assert "if (state.suppressRender) return;" in render_body

    activate = source[source.index("function activate()") : source.index("function isHomeActive()")]
    # First visit: prefs remain a hard gate (a wedged read surfaces recovery
    # UI without revealing defaults). The gate's observable behavior — loader
    # held until delayed prefs resolve, then one content paint — is pinned by
    # the jsdom test test_home_waits_for_delayed_vtl_preferences_before_content_paint;
    # these assert only the pieces with no behavioral coverage.
    assert "state.prefsError" in activate
    assert "P.load()" in activate
    assert "syncHomePrefs(loaded)" in activate
    assert "state.paintedResonanceUnit !== state.resonanceUnit" in activate
    assert "state.ready = true" in activate

    # Warm revisit: keep last visit's content, quiet refresh, repaint only if the
    # data changed — not once per fetch (the return-to-Home flicker). A per-visit
    # reset (cleared error banner / collapsed activity list) still forces one
    # repaint, since the quiet refresh only repaints on changed *data* and
    # dataSig() deliberately excludes that transient view-state.
    assert "if (state.ready) {" in activate
    assert "!homeHasContent() || resetChanged" in activate
    assert "refresh();" in activate
    refresh = source[source.index("function refresh()") : source.index("function activate()")]
    assert "state.suppressRender = true;" in refresh
    assert "if (refreshEpoch !== state.refreshEpoch) return;" in refresh
    assert "if (dataSig() !== before) render();" in refresh

    # The loader is a status region, not content.
    assert "function renderLoader(" in source
    assert '"Loading your progress"' in source
    assert '"Preferences unavailable"' in source
    assert 'text: "Reload and try again"' in source



def test_home_counts_and_marks_practice_linked_analyses() -> None:
    """'N analyzing' used to count only Home-surface uploads, so a
    practice-initiated analysis showed '0 analyzing' next to a card that was
    mid-analysis. Unresolved practice session_ids are probed via GET
    /jobs/{id}: running jobs render an Analyzing pill, join the header count,
    and are followed to completion; dangling ids render as before."""
    source = (STATIC_DIR / "home.ts").read_text()

    assert "function probePendingAnalyses()" in source
    assert "application.getJob(id)" in source
    assert 'state.practiceWatch[id] = "analyzing"' in source
    assert 'state.practiceWatch[id] = "gone"' in source
    assert "application.watchJob(id" in source
    # Deleted rows close their SSE follow instead of leaking it, and
    # connectivity failures (probe error / reconnect cap) clear the
    # bookkeeping so the next refresh retries instead of freezing the row.
    assert "practiceWatchers[id].close()" in source
    assert "delete state.practiceWatch[id]" in source
    # The header number includes them.
    assert '(ctx.state.inflight.size + pendingAnalyzing) + " analyzing"' in source
    # The card says Analyzing instead of silently omitting the Open button.
    assert 'analyzing ? statusPill("analyzing") : null' in source
    # Repaint gate must notice probe-state changes on warm revisits.
    assert "JSON.stringify(state.practiceWatch)" in source


def test_home_entrance_animation_plays_only_on_first_paint() -> None:
    """Every Home repaint is a full DOM rebuild; replaying the .reveal rise
    and the LED sweep on each one made a background refresh or a delete read
    as the whole page reloading. Home marks the view settled after the first
    content paint, and the stylesheet suppresses the entrance under that flag
    — asserted in BOTH the source and the committed bundle, so a forgotten
    `make css` fails here instead of shipping the flicker back."""
    home = (STATIC_DIR / "home.ts").read_text()
    assert 'view.classList.add("settled")' in home

    src_css = Path("web/ui-src/input.css").read_text()
    bundle = Path("src/vocal_analyzer/web/static/dist/app.css").read_text()
    for css in (src_css, bundle):
        assert "#home-view.settled .reveal" in css
        assert "#home-view.settled .led .seg" in css


def test_home_progress_frames_patch_the_inflight_row_not_the_whole_surface() -> None:
    """An SSE progress frame arrives several times/sec per upload and only
    moves that upload's bar + label. The old handler called render() on every
    frame, tearing down and rebuilding the entire surface (hero, three LED
    meters, the trend SVG, the recordings list). The progress handler now
    patches just the row (patchInflightRow) and only falls back to a full
    render when the row isn't on screen — the M8 hot path."""
    source = (STATIC_DIR / "home.ts").read_text()

    # The in-flight row carries the id + bar/label hooks the patch targets.
    assert '"data-inflight": String(id)' in source
    assert '"data-inflight-bar": ""' in source
    assert '"data-inflight-progress": ""' in source
    assert "function patchInflightRow(id: string)" in source

    # The progress handler must patch first and only render() as a fallback —
    # never call render() unconditionally on a progress frame again.
    progress = source[source.index('if (event.type === "progress") {') :]
    progress = progress[: progress.index('event.type === "done"')]
    assert "if (!patchInflightRow(jobId)) render();" in progress
    assert progress.count("render();") == 1, "progress frames must not force a full render"
