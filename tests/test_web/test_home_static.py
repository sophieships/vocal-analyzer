"""Static wiring coverage for the Home surface (home.js).

home.js is DOM-heavy, so (like test_practice_static.py) these tests pin the
contract-critical wiring as source assertions; the pure ordering/threshold
math lives in home-math.js and is node-tested in test_home_math_js.py.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_home_similarity_trajectory_is_optional_and_nonfatal() -> None:
    source = (STATIC_DIR / "home.js").read_text()
    api_source = (STATIC_DIR / "api-client.js").read_text()

    assert "similarityTrajectory: (reference = 'earliest')" in api_source
    assert "getJson(api.similarityTrajectory())" in source
    assert "M.similaritySeries(ctx.state.similarityTrajectory)" in source
    assert "if (hasSimilarity)" in source
    assert "Home: failed to load similarity trajectory" in source
    assert "not a gender score" in source
    load = source[source.index("function loadSessions()") : source.index("function uploadFiles")]
    assert "return getJson(api.listSessions())" in load
    assert "Promise.allSettled([" not in load


def test_home_latest_refresh_owns_paint_and_explicit_null_targets_stay_null() -> None:
    source = (STATIC_DIR / "home.js").read_text()

    refresh = source[source.index("function refresh()") : source.index("function homeCap()")]
    assert "var refreshEpoch = ++state.refreshEpoch;" in refresh
    assert "if (refreshEpoch !== state.refreshEpoch) return;" in refresh

    channel_band = source[
        source.index("function channelBand") : source.index("function channelByKey")
    ]
    assert "Object.prototype.hasOwnProperty.call(targets, channel.target)" in channel_band
    assert "return configured" in channel_band
    assert ": null;" in channel_band
    # The editor permits expressiveness highs up to 12 ST; the Home meter must
    # expand beyond its legacy 0-8 display span instead of clipping that band.
    channel_cell = source[
        source.index("function channelCell") : source.index("function trendSpanLabel")
    ]
    assert "var meterMax = Math.max(" in channel_cell
    assert "rawBand ? rawBand[1] : channel.max" in channel_cell


def test_home_practice_fetch_fails_loudly_and_keeps_cached_rows() -> None:
    """A 5xx from the practice-records fetch must hit the catch (the old !ok
    branch silently replaced already-rendered rows with []), and the catch
    must keep the cached list — Practice's save confirmation promises
    "View it on Home", so saved sessions can't blink out on a hiccup."""
    source = (STATIC_DIR / "home.js").read_text()

    # Both getJson paths reject on a non-2xx (the deduper throws with the
    # status attached; the fallback throws the same shape), so a 5xx always
    # lands in loadPractice's catch instead of a silent blank.
    assert "getJson(api.practiceRecords())" in source
    # The old swallow-and-blank idiom must not come back.
    assert "resp.ok ? resp.json() : { items: [] }" not in source


def test_home_recordings_renders_the_clustered_activity_stream() -> None:
    """The recordings list is the only surface saved practice appears on (the
    recent_practice block is retired). Practice takes now group into per-day,
    per-exercise sessions via the node-tested clusterPractice, and analysis
    sessions interleave by time; a renamed key or dropped branch would
    silently hide every saved session. The clustering/ordering itself is
    covered in test_home_math_js.py."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "M.clusterPractice(records)" in source
    # A single-take session still renders as one practice row; a multi-take
    # session renders as an expandable cluster row.
    assert "practiceRow(c.takes[0], r.sessionId, r.analyzing)" in source
    assert "clusterRow(c, resolve, ctx)" in source
    # Expanded cluster rows render each take through practiceRow (Open in
    # Studio / delete preserved per take).
    assert "cluster.takes.map(function (t) {" in source
    assert "practiceRow(t, r.sessionId, r.analyzing)" in source
    # Practice rows keep their metadata and read as practice, not recordings.
    assert 'rec.exercise || "Free practice"' in source
    assert 'text: "Practice"' in source
    # Expansion is transient per-visit state, reset on activate like the cap.
    assert "state.expandedClusters = {}" in source


def test_home_hero_hear_progress_entry_is_gated() -> None:
    """The "Hear your progress" hero entry is a deep link into Studio's A/B
    compare, shown only when home-math.compareEligible earns it (>=2 analyzed
    sessions >=14 days apart) — hearProgressButton returns null otherwise so it
    stays hidden."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "function hearProgressButton(ctx)" in source
    assert "M.compareEligible(ctx.state.sessions)" in source
    assert "if (!pair) return null;" in source
    assert "Hear your progress" in source
    # The button is placed in the hero action group.
    assert "hearProgressButton(ctx)," in source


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
    # The recording-row delete still tolerates 404 (already gone) inline.
    assert "resp.status !== 404" in source

    # The branchy two-step chain (record, then linked session; which-half +
    # auth-aware messaging) moved to home-logic.js (#345) — home.js only
    # orchestrates. Behavior is pinned by the node test test_home_logic_js.py;
    # here we just assert the thin wiring: deletePracticeRow delegates to the
    # extracted chain, only surfaces a chain rejection's user-facing message
    # (never a raw internal error string), and routes both legs through the
    # one coalesced refresh().
    start = source.index("function deletePracticeRow")
    chain = source[start : source.index("function practiceRow")]
    assert "HL.deletePracticeChain(fetch, api, rec, sessionId)" in chain
    assert 'typeof err.recordDeleted === "boolean"' in chain
    assert "fromChain ? err.message :" in chain
    # Success and catch both go through the coalesced refresh() — both lists
    # reload together and the surface repaints once, so a delete can't
    # visibly rebuild the page once per fetch.
    assert chain.count("refresh();") == 2
    assert "loadSessions()" not in chain and "loadPractice()" not in chain
    # The extracted chain itself owns the record/session DELETEs + partial
    # message, honors 404 on both legs, and routes 401/403 through the shared
    # vaAuthFetch copy (#446) before the generic delete copy.
    logic = (STATIC_DIR / "home-logic.js").read_text()
    assert 'fetchFn(api.deletePracticeRecord(rec.id), { method: "DELETE" })' in logic
    assert "fetchFn(api.deleteSession(sessionId)" in logic
    assert "recordDeleted = true;" in logic
    assert "Removed the practice entry, but its full analysis couldn't be deleted" in logic
    assert logic.count("!== 404") >= 2  # both legs tolerate already-gone
    assert "root.vaAuthFetch.authErrorMessage(status)" in logic
    # home.js shares home-logic's httpError (one copy of the #446 semantics).
    assert "var httpError = HL.httpError;" in source


def test_home_confirmed_delete_prunes_local_state_before_refresh() -> None:
    """A server-confirmed delete drops the row from the cached lists before the
    reconciling refresh, so a transient refresh failure can't leave a
    confirmed-gone row lingering (#347). deleteSessionRow prunes the session;
    deletePracticeRow prunes the record (+ its linked session on full success,
    record-only on a partial failure). pruneDeleted repaints, so the removal is
    visible independent of the refresh."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "function pruneDeleted(recordId, sessionId)" in source
    assert "state.practiceRecords = state.practiceRecords.filter(" in source
    assert "state.sessions = state.sessions.filter(" in source
    # An ambient in-flight GET for either list is coalesced by vaDedupFetch and
    # predates the delete — the reconciling refresh() must not share it, or the
    # pruned row silently resurrects. pruneDeleted invalidates both entries.
    assert "window.vaDedupFetch.invalidate(api.listSessions())" in source
    assert "window.vaDedupFetch.invalidate(api.practiceRecords())" in source
    assert "window.vaDedupFetch.invalidate(api.similarityTrajectory())" in source
    assert "M.pruneSimilarityTrajectory(" in source
    assert "state.sessionLoadEpoch += 1" in source
    assert "if (requestEpoch !== state.sessionLoadEpoch) return;" in source

    # Recording-row delete prunes the session once the server confirmed.
    session_fn = source[
        source.index("function deleteSessionRow") : source.index("function refreshStudioRail")
    ]
    assert "pruneDeleted(null, sessionId);" in session_fn

    # Practice-row delete: both-legs success prunes record + session; a partial
    # failure (record gone, session leg failed) prunes the record ONLY, leaving
    # the orphaned session to resurface as its own row.
    practice_fn = source[
        source.index("function deletePracticeRow") : source.index("function practiceRow")
    ]
    assert "pruneDeleted(rec.id, sessionId);" in practice_fn
    # Partial-failure prune is gated on the error COMING FROM THE CHAIN — a
    # non-chain throw (e.g. from the post-confirm steps) has no recordDeleted
    # verdict and must not prune anything.
    assert "if (fromChain && err.recordDeleted) pruneDeleted(rec.id, null);" in practice_fn


def test_home_gender_coding_pill_is_a_toggle_reading_the_resolver() -> None:
    """The pill is a real switch now: it reads the effective per-surface flag
    from the shared resolver (override → global config), stays neutral until
    that resolves, and clicking pins this page's exception — it used to be a
    link to Settings styled like a toggle."""
    source = (STATIC_DIR / "home.js").read_text()

    assert 'state.genderCoding = G.effective("home")' in source
    assert 'G.setSurface("home", state.genderCoding ? "off" : "on")' in source
    assert 'ctx.state.genderCoding === false ? " off" : ""' in source
    assert '"Gender coding · " + (ctx.state.genderCoding ? "on" : "off")' in source
    assert 'on: { click: toggleGenderCoding }' in source
    # Activation must actually refresh it, or a Settings round trip goes stale.
    assert "loadDisplayConfig()" in source
    # And prefs changes (a toggle here or a Settings global flip) repaint live.
    assert "window.vaGenderPrefs.subscribe(onPrefsChange)" in source
    # The old always-navigates link must not come back.
    assert 'href: "#settings",\n                  title: "Gender coding' not in source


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

    # The cap counts rows (clusters + sessions), not individual takes.
    assert "items.slice(0, ACTIVITY_CAP)" in source
    assert '"Show all " + total + " recordings' in source
    assert "state.showAllActivity = !state.showAllActivity" in source
    # The reset must live in activate() so every visit re-opens compact and
    # with every clustered session collapsed.
    activate_body = source[
        source.index("function activate()") : source.index("function isHomeActive()")
    ]
    assert "state.showAllActivity = false" in activate_body
    assert "state.expandedClusters = {}" in activate_body


def test_home_holds_one_loader_until_data_is_ready() -> None:
    """Home renders from cache the instant activate() runs — before the boot
    fetches resolve, that cache is empty. Rather than paint an empty/"—" pass
    (or a content-shaped skeleton, which read as a finished page that then
    "reloaded"), render() holds a single loader until state.ready, then paints
    the real content once. The gate keys on state.ready, which activate() flips
    only after prefs and the other boot fetches settle. A preference failure or
    timeout keeps content gated and offers a full-page retry, so saved units can
    never first-paint as defaults. A warm revisit paints immediately, no gate."""
    source = (STATIC_DIR / "home.js").read_text()

    render_body = source[
        source.index("function render()") : source.index("function homeHasContent()")
    ]
    assert "if (!state.ready) { renderLoader(" in render_body
    assert render_body.index("renderLoader(") < render_body.index("D.renderLayout(")
    # render() is suppressible so a revisit refresh doesn't repaint per fetch.
    assert "if (state.suppressRender) return;" in render_body

    activate = source[source.index("function activate()") : source.index("function isHomeActive()")]
    # First visit: prefs remain a hard gate; other boot data may time out. A
    # wedged preference read surfaces recovery UI without revealing defaults.
    assert "var bootFetches = Promise.allSettled([" in activate
    assert "loadSessions(), loadPractice(), loadDisplayConfig()," in activate
    assert "var bootReady = Promise.race([" in activate
    assert "new Promise(function (resolve) { setTimeout(resolve, 4000); })" in activate
    assert "var prefsTimer = setTimeout(function ()" in activate
    assert "}, 10000);" in activate
    assert "state.prefsError" in activate
    assert "return bootReady.then(reveal);" in activate
    assert "Promise.allSettled([prefs" not in activate
    assert "setTimeout(reveal" not in activate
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
    assert "!homeHasContent() || resetChanged || prefsChanged" in activate
    assert "refresh();" in activate
    refresh = source[source.index("function refresh()") : source.index("function activate()")]
    assert "state.suppressRender = true;" in refresh
    assert "if (refreshEpoch !== state.refreshEpoch) return;" in refresh
    assert "if (dataSig() !== before) render();" in refresh

    # The loader is a status region, not content (the per-block skeleton is gone).
    assert "function renderLoader(" in source
    assert "function renderSkeleton(" not in source
    assert '"Loading your progress"' in source
    assert '"Preferences unavailable"' in source
    assert 'text: "Reload and try again"' in source


def test_home_resonance_transform_loads_before_first_paint() -> None:
    """The VTL converter must exist before Home can reveal persisted cm prefs."""
    index = (STATIC_DIR / "index.html").read_text()

    assert index.index('<script src="settings-logic.js">') < index.index(
        '<script src="home.js">'
    )


def test_default_home_layout_includes_the_practice_loop_blocks() -> None:
    """The default layout must carry suggested_focus (the "Suggested focus →
    Practice this" loop, which was registered but reachable only via a manual
    Customize add) and the new this_month stats block."""
    source = (STATIC_DIR / "home.js").read_text()
    layout_start = source.index("var DEFAULT_HOME_LAYOUT")
    layout = source[layout_start : source.index("];", layout_start)]

    assert 'type: "suggested_focus"' in layout
    assert 'type: "this_month"' in layout


def test_home_reload_refreshes_sessions_and_practice_together() -> None:
    """A merged practice row's linked/analyzing state derives from sessions
    AND practice records; the public reload hook used to refresh sessions
    only, so a practice-initiated analysis finishing could repaint the card
    from half-fresh inputs (the stale 'no Open in Studio' bug). It now IS the
    coalesced refresh(), which reloads both lists with per-fetch renders
    suppressed and repaints at most once."""
    source = (STATIC_DIR / "home.js").read_text()

    start = source.index("window.VocalAnalyzerHome = {")
    hook = source[start:]
    assert "reload: refresh," in hook


def test_home_counts_and_marks_practice_linked_analyses() -> None:
    """'N analyzing' used to count only Home-surface uploads, so a
    practice-initiated analysis showed '0 analyzing' next to a card that was
    mid-analysis. Unresolved practice session_ids are probed via GET
    /jobs/{id}: running jobs render an Analyzing pill, join the header count,
    and are followed to completion; dangling ids render as before."""
    source = (STATIC_DIR / "home.js").read_text()

    assert "function probePendingAnalyses()" in source
    assert "fetch(api.getJob(id))" in source
    assert 'state.practiceWatch[id] = "analyzing"' in source
    assert 'state.practiceWatch[id] = "gone"' in source
    assert "window.vaJobEvents.watchJob(id" in source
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
    home = (STATIC_DIR / "home.js").read_text()
    assert 'view.classList.add("settled")' in home

    src_css = Path("web/ui-src/input.css").read_text()
    bundle = (STATIC_DIR / "dist" / "app.css").read_text()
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
    source = (STATIC_DIR / "home.js").read_text()

    # The in-flight row carries the id + bar/label hooks the patch targets.
    assert '"data-inflight": String(id)' in source
    assert '"data-inflight-bar": ""' in source
    assert '"data-inflight-progress": ""' in source
    assert "function patchInflightRow(id)" in source

    # The progress handler must patch first and only render() as a fallback —
    # never call render() unconditionally on a progress frame again.
    progress = source[source.index("onProgress: function (data) {") :]
    progress = progress[: progress.index("onDone:")]
    assert "if (!patchInflightRow(jobId)) render();" in progress
    assert progress.count("render();") == 1, "progress frames must not force a full render"
