"""Static wiring coverage for the Studio library rail (studio-library.js).

The rail is the master half of Studio's master-detail view; these tests pin
the contract-critical wiring as source assertions (the project convention for
DOM-heavy modules — see test_practice_static.py).
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_library_rail_is_wired_into_the_studio_shell() -> None:
    index = (STATIC_DIR / "index.html").read_text()

    assert 'id="studio-library"' in index
    # The module must load before app.js, which calls init() at boot.
    assert index.index("studio-library.js") < index.index('src="app.js"')


def test_library_selection_flows_through_app_js() -> None:
    """Clicks report to app.js (which owns the detail pane); session loads
    mark the active row; deletes clear it; the rail refreshes exactly once
    per event — on delete, on job completion, on job error (so a retried job
    that fails AGAIN returns to the Needs-attention group), and on a benign
    already-done retry conflict (loadResults must not add a second pass, and
    the hidden legacy history no longer refreshes at all)."""
    app = (STATIC_DIR / "app.js").read_text()

    assert "onSelect: (sessionId) => openSession(sessionId)" in app
    assert "onDelete: (sessionId, opts) => deleteSession(sessionId, opts)" in app
    assert "window.VocalAnalyzerStudioLibrary.setActive(currentSessionId)" in app
    assert "window.VocalAnalyzerStudioLibrary.setActive(null)" in app
    assert app.count("window.VocalAnalyzerStudioLibrary.refresh()") == 4
    assert "history.refresh()" not in app


def test_confirmed_delete_removes_the_row_optimistically() -> None:
    """A server-confirmed delete drops the row from local state before the
    reconciling refresh, so a transient refresh failure can't leave a
    confirmed-gone row lingering (#347). app.js calls removeLocal right before
    refresh; studio-library.js filters state.sessions and repaints. The
    behavior is pinned by test_studio_delete_dom.py; this is the wiring guard."""
    app = (STATIC_DIR / "app.js").read_text()
    lib = (STATIC_DIR / "studio-library.js").read_text()

    # removeLocal fires on the confirmed-delete path, BEFORE the refresh.
    assert "window.VocalAnalyzerStudioLibrary.removeLocal(sessionId)" in app
    remove_idx = app.index("window.VocalAnalyzerStudioLibrary.removeLocal(sessionId)")
    # The very next StudioLibrary call is the reconciling refresh.
    next_refresh = app.index("window.VocalAnalyzerStudioLibrary.refresh()", remove_idx)
    assert next_refresh > remove_idx

    assert "function removeLocal(sessionId)" in lib
    assert "state.sessions = state.sessions.filter(" in lib
    assert "removeLocal: removeLocal," in lib  # exported on the public API
    # An ambient in-flight /sessions GET is coalesced by vaDedupFetch and
    # predates the delete — the reconciling refresh must not share it, or the
    # pruned row silently resurrects. removeLocal invalidates the entry.
    assert "vaDedupFetch.invalidate(window.apiClient.listSessions())" in lib


def test_library_rows_read_like_home_recordings() -> None:
    """Same display language as Home: live takes read as 'Live session',
    rows carry date · duration · median pitch, and the active row is an
    aria-pressed toggle."""
    source = (STATIC_DIR / "studio-library.js").read_text()

    # Display language comes from the SHARED vaRecFormat module (the literal
    # guarantee that rail rows and Home rows can't drift apart again).
    assert "var F = window.vaRecFormat" in source
    assert "F.displayName(session)" in source
    assert "F.medianHz(f0)" in source
    assert "F.dateLabel(session.timestamp)" in source
    assert "F.clock(session.duration_seconds)" in source
    assert '"aria-pressed"' in source
    assert 'classList.toggle("on", on)' in source


def test_library_rows_carry_a_delete_affordance() -> None:
    """Every row deletes in place (the only delete path used to be the
    hidden legacy sidebar — recordings were effectively undeletable). The
    control sits beside the select button (buttons cannot nest), names its
    target for screen readers, and routes through app.js, which owns the
    confirm + open-pane teardown."""
    source = (STATIC_DIR / "studio-library.js").read_text()
    css = (STATIC_DIR / "app.css").read_text()

    assert 'class: "lib-row-del"' in source
    assert '"aria-label": "Delete " + name' in source
    assert "if (state.onDelete) state.onDelete(session.id);" in source
    assert "state.onDelete = callbacks && callbacks.onDelete;" in source
    # Hidden-until-hover must stay keyboard-reachable: opacity, not display.
    assert ".lib-row-del:focus-visible" in css


def test_library_surfaces_errored_analyses_in_their_own_group() -> None:
    """A failed analysis (invisible before #348 — Home's inflight map is
    page-session-only and the done-list excludes it) renders as a distinct
    .lib-row-errored row with its error message, under a quiet heading, without
    reordering or diluting the saved-session list. The message is server text
    rendered via el's textContent, never raw HTML."""
    source = (STATIC_DIR / "studio-library.js").read_text()
    css = (STATIC_DIR / "app.css").read_text()

    # Populated from the additive `errored` sibling array, not `items`.
    assert "state.errored = (data && data.errored) || [];" in source
    assert "function erroredRow(item)" in source
    assert "function renderErrored()" in source
    assert 'class: "lib-row lib-row-errored"' in source
    # The failure reason is textContent (el `text`), never a raw-HTML setter.
    assert 'class: "lib-row-errmsg block mt-0.5", text: item.error' in source
    assert '"data-errored-id": item.id' in source
    # An errored-only library still surfaces the group (never a false empty state).
    assert "if (!state.sessions.length && !state.errored.length) {" in source

    assert ".lib-row-errored" in css
    assert ".lib-errored-head" in css


def test_errored_rows_can_be_retried() -> None:
    """An errored analysis carries a Retry control that reports to app.js, which
    POSTs the analyze go-signal (error→queued, the same endpoint the held Save
    uses) and drops the row optimistically via removeErrored (#348)."""
    lib = (STATIC_DIR / "studio-library.js").read_text()
    app = (STATIC_DIR / "app.js").read_text()

    assert 'class: "lib-row-retry"' in lib
    assert "if (!state.busy[item.id] && state.onRetry) state.onRetry(item.id);" in lib
    assert "state.onRetry = callbacks && callbacks.onRetry;" in lib
    assert "function removeErrored(jobId)" in lib
    assert "removeErrored: removeErrored," in lib
    # The errored optimistic-drop follows the session rule: invalidate the
    # coalesced /sessions entry so a pre-retry snapshot can't resurrect the row.
    assert "state.errored = state.errored.filter(" in lib

    assert "onRetry: (jobId) => retryErroredJob(jobId)" in app
    assert "async function retryErroredJob(jobId)" in app
    # Retry hits the analyze endpoint and watches the re-queued job run.
    assert "window.apiClient.analyzeHeldJob(jobId)" in app
    assert "window.VocalAnalyzerStudioLibrary.removeErrored(jobId)" in app
    assert "subscribeToJob(jobId, { generation: eventGeneration })" in app
    # Auth refusals route to the shared "set your key in Settings" copy.
    assert "window.vaAuthFetch.authErrorMessage(resp.status)" in app

    # In-flight guard: a double-click must not double-POST, and the losing
    # request's 409 must not read as a failure after the retry succeeded — the
    # row's controls disable for the duration, and an "already on its way" 409
    # (details.status queued/analyzing/transcribing/done) is treated as benign.
    assert "const retriesInFlight = new Set();" in app
    assert "if (retriesInFlight.has(jobId)) return;" in app
    assert "window.VocalAnalyzerStudioLibrary.setErroredBusy(jobId, true)" in app
    assert "window.VocalAnalyzerStudioLibrary.setErroredBusy(jobId, false)" in app
    assert "retriesInFlight.delete(jobId);" in app
    assert "conflictStatus === 'queued'" in app
    assert "function setErroredBusy(jobId, busy)" in lib
    assert "setErroredBusy: setErroredBusy," in lib


def test_errored_rows_without_audio_offer_delete_only() -> None:
    """The server ships has_audio on each errored row; a row whose audio was
    already reclaimed (retention sweep, manual cleanup) must not offer a Retry
    that can only 404 — it renders delete-only with an honest hint."""
    lib = (STATIC_DIR / "studio-library.js").read_text()

    assert "var canRetry = item.has_audio !== false;" in lib
    assert '"Audio no longer available — delete only."' in lib
    assert "retry = canRetry ? el(" in lib


def test_errored_rows_can_be_deleted() -> None:
    """An errored analysis carries a Delete control routed through app.js's
    shared onDelete → confirm → DELETE /sessions/{id} (which now accepts errored
    jobs) → optimistic prune. removeLocal prunes the errored array too, and the
    delete surfaces auth-aware error copy (#342/#348)."""
    lib = (STATIC_DIR / "studio-library.js").read_text()
    app = (STATIC_DIR / "app.js").read_text()

    # The errored row's Delete reuses the session affordance + onDelete callback.
    assert 'class: "lib-row-del"' in lib
    assert (
        "if (!state.busy[item.id] && state.onDelete) "
        "state.onDelete(item.id, { errored: true });"
    ) in lib
    # removeLocal (app.js's confirmed-delete drop) prunes BOTH arrays, so a
    # deleted failure doesn't linger if the reconciling refresh fails.
    assert "state.errored = state.errored.filter(function (e) {" in lib
    assert "return e.id !== sessionId; });" in lib
    # An errored row keeps Delete visible (no hover-reveal select target).
    css = (STATIC_DIR / "app.css").read_text()
    assert ".lib-row-errored .lib-row-del" in css

    # Session delete (shared by errored rows) routes auth refusals to the shared
    # copy instead of a generic message.
    assert "vaAuthFetch.authErrorMessage(resp.status)" in app
    assert app.count("authErrorMessage(resp.status)") >= 2  # delete + retry
    # Errored takes aren't saved sessions — the confirm names what is deleted.
    assert "'Delete this failed analysis? This also removes its audio.'" in app
    assert "opts && opts.errored" in app


def test_library_rail_collapses_and_remembers_per_device() -> None:
    """The rail folds to a single re-opener so one analysis can own the
    page. Collapse is per-device view state (localStorage, like the theme),
    never a server pref; the toggles announce state via aria-expanded, and
    the desktop grid yields the column via :has."""
    source = (STATIC_DIR / "studio-library.js").read_text()
    css = (STATIC_DIR / "app.css").read_text()

    assert 'var COLLAPSE_KEY = "va-studio-library-collapsed";' in source
    assert "localStorage.getItem(COLLAPSE_KEY)" in source
    assert "localStorage.setItem(COLLAPSE_KEY, state.collapsed" in source
    assert 'host.classList.toggle("collapsed", state.collapsed)' in source
    assert source.count('"aria-expanded"') >= 2
    assert '"aria-label": "Show the library"' in source
    assert '"aria-label": "Hide the library"' in source
    # localStorage may throw (private mode) — the default must be visible.
    assert "return false; // private mode etc." in source

    assert "#analyzer-view .dashboard:has(.studio-library.collapsed)" in css


def test_library_refresh_failures_keep_the_current_list() -> None:
    """Refresh failures keep an already-loaded list; a failed FIRST load
    renders an error with a Retry — not the affirmative 'No recordings yet'
    copy, which would tell a user with fifty sessions their library is
    empty."""
    source = (STATIC_DIR / "studio-library.js").read_text()

    assert 'throw new Error("session list fetch failed (" + r.status + ")")' in source
    assert "keeping the current list" in source
    assert "state.failed = true;" in source
    assert "state.failed = false;" in source
    assert '"Couldn\'t load the library."' in source
    assert 'text: "Retry"' in source
    assert "on: { click: refresh }" in source


def test_library_compare_affordance_is_gated_on_a_suggested_pair() -> None:
    """The rail's Compare button renders only when vaCompareLogic.suggestPair
    finds a real A/B pair (B = the open/newest take, A = a strictly earlier
    take) — never a dead-end button — and hands the pair to app.js, which owns
    the deep link. The suggestion math itself is node-tested in
    test_compare_logic_js.py."""
    source = (STATIC_DIR / "studio-library.js").read_text()

    assert "C.suggestPair(state.sessions, state.activeId)" in source
    assert "if (!pair || !state.onCompare) return;" in source
    assert 'text: "Compare A/B"' in source
    # A selection change re-fills ONLY the Compare slot (B tracks the open
    # take) — a full render() would collapse the rail's scroll position and
    # drop keyboard focus from the clicked row (review round 2).
    assert "if (changed) syncCompareSlot();" in source
    assert 'host.querySelector(".lib-compare-slot")' in source

    app_js = (STATIC_DIR / "app.js").read_text()
    assert "onCompare: (aId, bId)" in app_js
    assert "window.vaCompareLogic.compareArg(aId, bId)" in app_js
