"""Static wiring coverage for the Practice surface (practice.js).

practice.js is DOM- and WebSocket-heavy, so (like
``test_realtime_exercise_controls_are_rendered_and_styled``) these tests pin
the contract-critical wiring as source assertions; the branchy display math is
node-tested via practice-logic.js instead.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_practice_sends_full_exercise_definition_not_id() -> None:
    """The server rejects a bare exercise id — the start config must carry the
    full definition resolved through the exercise library map."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "state.exercisesById[ex.id] = ex" in source
    assert "state.exercisesById[state.exercise]" in source
    assert "if (exercise) config.exercise = exercise" in source
    # The old broken form must not come back: the raw id string as the config.
    assert "config.exercise = state.exercise;" not in source


def test_practice_start_freezes_bands_after_the_panel_clear() -> None:
    """start() freezes the scoring bands into state.take — AFTER
    clearSessionPanel, which thaws (a freeze before the clear would be
    silently undone and every take would score against the live bands
    again). The behavioural half lives in test_home_practice_dom.py
    (practice_band_freeze.json); this pins the ordering the jsdom harness
    bypasses by seeding state directly."""
    source = (STATIC_DIR / "practice.js").read_text()
    start_body = source[source.index("function start()") : source.index("function stop()")]

    freeze = start_body.index("state.take = {")
    clear = start_body.index("clearSessionPanel();")
    assert clear < freeze, "start() must freeze the bands AFTER clearSessionPanel thaws"
    # The freeze carries the bands AND their load provenance: the recap's
    # band-less reason must be the take's own, not the latest refresh's.
    assert "targetLoadFailed: state.targetLoadFailed," in start_body
    assert "takeLoadFailed()" in source
    # And the thaw sites the freeze depends on: resolution of the take's story
    # (clearSessionPanel) and recap-less failure paths (resetTransport).
    assert source.count("state.take = null;") == 2


def test_practice_locks_exercise_selector_while_running() -> None:
    source = (STATIC_DIR / "practice.js").read_text()

    assert "ui.exerciseSelect.disabled = true" in source
    assert "ui.exerciseSelect.disabled = false" in source


def test_practice_gauge_choice_is_persisted_via_layout_preferences() -> None:
    """The Pitch/Resonance/Both picker writes the ring block's fields through
    the shared prefs store (catalog-validated server side) and re-renders from
    the store's notifications — never from local state alone."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "P.patch({ layout: { practice: blocks } }, optimistic)" in source
    assert "window.vaPrefs.subscribe" in source
    assert "L.gaugeFields(" in source
    # Both gauges are defined against their canonical registry field ids.
    assert "f0:" in source
    assert "formant_dispersion:" in source


def test_practice_gauge_click_before_prefs_load_still_persists() -> None:
    """Clicking the picker before the prefs GET resolves used to fall into the
    local-only branch: the choice was never PATCHed, and the late GET stomped
    the gauges back with no explanation. With no prefs to clone, apply the
    click locally and still PATCH (the server response reconciles the store)."""
    source = (STATIC_DIR / "practice.js").read_text()

    start = source.index("function setGauges")
    set_gauges = source[start : source.index("function practiceLayoutBlocks")]
    assert "if (P && P.patch) {" in set_gauges
    assert "var optimistic = null;" in set_gauges
    # The local apply happens inside the no-prefs-yet branch, before the PATCH.
    assert set_gauges.index("state.gaugeFields = fields.slice();") < set_gauges.index("P.patch(")
    # The prefs-loaded-only gate must not come back.
    assert "P.patch && prefs" not in set_gauges


def test_practice_gauges_read_targets_for_both_metrics() -> None:
    source = (STATIC_DIR / "practice.js").read_text()

    assert "data.targets.pitch" in source
    assert "data.targets.resonance" in source
    assert "state.resonanceTarget" in source


def test_practice_aside_offers_symmetric_target_editing() -> None:
    """Both target rows in the aside read as bands with the same Settings
    affordance — resonance is not a live readout there (the gauges carry live
    values); it shows the targeted dispersion band or an honest 'Not targeted'."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert source.count('text: "edit target"') == 2
    assert "Resonance target" in source
    assert '"Not targeted"' in source
    assert "ui.resTargetText.textContent = state.resonanceTarget" in source
    # The old live-dispersion aside readout must not come back.
    assert "ui.dispText" not in source


def test_practice_holds_one_loader_until_targets_ready() -> None:
    """build() used to draw the cockpit immediately, so a fresh load showed the
    hardcoded default band arc + "—" targets and then jumped to the loaded band
    half a second later. activate() now holds a single loader until prefs (which
    gauges to show), the target band, and the profile name SETTLE, then reveals
    the fully-populated surface once. allSettled (not all) reveals even if a
    fetch fails; a setTimeout safety keeps a hung request from stranding the
    user; warm revisits skip the gate. The reveal needs the loaders to be
    awaitable, so loadTarget/loadProfileName must return their promises, and the
    loader toggles the captured bar/main handles."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "ready: false," in source  # the first-paint gate flag

    # The awaited loaders return their promises (so allSettled can gate on them).
    assert "return fetch(api.listSessions())" in source
    assert "return fetch(api.getConfig())" in source

    # The loader toggles the captured chrome handles instead of leaving content up.
    assert "ui.bar = el(" in source and "ui.main = main;" in source
    assert "function showLoader(" in source
    assert '"aria-label": "Loading your practice targets"' in source
    # Reveal with "flex", not "" — .style.display = "" wipes the loader's own
    # display:flex and collapses the dots to the top-left (block fallback); only
    # "flex" keeps it viewport-centred like Home's loader.
    assert 'ui.loader.style.display = on ? "flex" : "none"' in source

    activate = source[source.index("function activate()") : source.index("function isActive()")]
    assert "if (state.ready) {" in activate  # warm revisit skips the gate
    assert "showLoader(true)" in activate
    assert "Promise.allSettled([prefs, loadTarget(), loadProfileName()]).then(reveal)" in activate
    assert "window.vaPrefs.load()" in activate
    assert "setTimeout(reveal, 4000)" in activate


def test_practice_band_text_starts_neutral_until_targets_load() -> None:
    """The aside used to render the hardcoded state.target default (145-175)
    as the initial band text, then snap to the loaded value once loadTarget
    resolved — a wrong band flashed to anyone whose profile differs. Both
    band readouts must start as a neutral "—" placeholder; loadTarget fills
    the real band (or an honest "Not targeted" when the profile targets none),
    so "—" reads as "loading", never as a claimed value. The gauge math keeps
    its silent numeric default — the ring shows "—" until you speak."""
    source = (STATIC_DIR / "practice.js").read_text()

    # The initial pitch readout no longer interpolates the numeric default
    # (the gauge math still reads state.target.low/high as call args — that
    # stays; only the "text: <interpolated band>" initial is gone).
    assert "text: state.target.low" not in source
    # Both band readouts start as the neutral "—" placeholder; the churny
    # class attribute (mono text-fog) is not part of the contract.
    assert 'ui.targetText = el("span"' in source
    assert 'ui.resTargetText = el("span"' in source
    assert source.count('text: "—"') >= 2

    # The aside renders through renderTargetAside — from the TAKE-SCOPED band
    # view (takeBands) — and stays quiet until the first load resolves, so
    # the boot "—" never becomes an assertion about an unknown profile.
    assert "if (!state.take && !state.targetLoaded && !state.targetLoadFailed) return;" in source
    assert "Math.round(bands.target.low)" in source
    assert ': "Not targeted";' in source


def test_practice_target_load_fails_loudly_and_keeps_the_last_band() -> None:
    """A 5xx from the targets fetch must hit the catch (not flow through as
    null data, which used to silently null a previously loaded resonance
    target mid-use) and must surface in the status line — the bands drive
    every verdict this surface renders and saves."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'throw new Error("targets fetch failed (" + r.status + ")")' in source
    assert "keeping the current band" in source
    # There are no default bands: with a band still loaded the status says the
    # take scores against the LAST band; with none it says the take runs
    # unscored. The old "may use defaults" copy must not come back.
    assert "feedback may use defaults" not in source
    assert "scoring against the last loaded band" in source
    assert "this take won't score pitch against a band" in source


def test_practice_tells_a_failed_target_load_apart_from_tracking_only() -> None:
    """A failed targets fetch leaves state.target null just like a
    tracking-only profile — but the two absences must never share copy: the
    recap said "No pitch band is targeted" (a positive claim about the user's
    own choice) behind what was actually a fetch error. The flag flips on the
    catch, clears on success, and picks the honest recap branch; the aside
    label says "Couldn't load" instead of the loading placeholder."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "targetLoadFailed: false," in source
    assert "state.targetLoadFailed = true;" in source
    assert "state.targetLoadFailed = false;" in source
    # The aside's failure label renders through the take-scoped provenance
    # (takeLoadFailed), as does the recap's band-less reason — a refresh
    # outcome that postdates the take must not rewrite the take's story.
    assert 'takeLoadFailed() ? "Couldn\'t load" : "Not targeted"' in source
    recap = source[source.index("ui.recapDelta.textContent") :]
    assert recap.index("takeLoadFailed()") < recap.index("No pitch band is targeted")
    assert "wasn't scored against a band" in source


def test_practice_exercise_list_failures_log_and_retry_on_revisit() -> None:
    """The exercise list used to load once behind a boot flag with HTTP errors
    swallowed — one bad response silently locked the surface into free
    practice for the page's whole life. Failures must log and clear the
    in-flight guard so the next activation retries."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'throw new Error("exercise list fetch failed (" + r.status + ")")' in source
    assert "state.exercisesLoaded || state.exercisesLoading" in source
    assert "state.exercisesLoading = false" in source
    assert "free practice only until it loads" in source
    # Neither the one-shot boot guard nor the swallow idiom may come back.
    assert "booted" not in source
    assert "r.ok ? r.json() : null" not in source


def test_practice_recap_takes_over_the_gauge_bay_on_stop() -> None:
    """The hero's left bay is a two-state machine: gauges while idle/running,
    the recap once a take ends. The recap borrows the gauges' prime space (no
    scrolling to a bottom section) and holds exactly one decision (Save/Discard
    — Start disarms in the sticky bar so a new take can't silently abandon the
    unsaved one), and saving hands the bay back with a confirmation that says
    where the session went."""
    source = (STATIC_DIR / "practice.js").read_text()

    # Stop → recap; start, Discard, and Save success → gauges.
    assert "showRecap();" in source
    assert source.count("showGauges();") >= 3
    # The recap state disarms Start so Save/Discard stays the one decision.
    recap_fn = source[source.index("function showRecap()") : source.index("function showGauges()")]
    assert "ui.startBtn.disabled = true" in recap_fn
    assert 'ui.recapPanel.style.display = ""' in source
    # Saving returns to the gauges with the where-it-went confirmation.
    assert 'text: "View it on Home →", attrs: { href: "#home" }' in source
    assert 'ui.savedNote.style.display = ""' in source
    # No double-submit: the button disarms on click and re-arms on failure.
    assert "ui.saveBtn.disabled = true" in source
    assert "ui.saveBtn.disabled = false" in source
    # Ear-first read order in the recap: listen back → self-rate → the (gated)
    # numbers → act. The rating leads the numbers by design.
    order = [
        "ui.recapPlayer,",
        "ui.ratingBlock,",
        "ui.numbersBlock,",
        "ui.summaryActions,",
    ]
    positions = [source.index(marker) for marker in order]
    assert positions == sorted(positions), "recap children are out of ear-first order"


def test_practice_recap_duration_freezes_at_the_stop_click() -> None:
    """The session length is captured when Stop is clicked, not when the
    server round-trip lands — otherwise the recap inflates by the teardown
    latency."""
    source = (STATIC_DIR / "practice.js").read_text()

    stop_fn = source[source.index("function stop()") : source.index("function resetTransport")]
    assert "state.stoppedAtMs = Date.now();" in stop_fn
    assert "var endMs = state.stoppedAtMs || Date.now();" in source


def test_practice_connection_drop_keeps_the_take() -> None:
    """The recap is computed client-side from already-streamed packets, so a
    realtime error mid-take must finish into the recap (Save still offered),
    not reset the transport and silently discard minutes of session data."""
    source = (STATIC_DIR / "practice.js").read_text()

    on_error = source[source.index("onError:") :]
    on_error = on_error[: on_error.index("onStatus:")]
    assert "state.running && state.pitchSamples.length" in on_error
    assert "finishSession();" in on_error
    assert "The take was kept — save or discard it." in on_error
    # Errors before any voiced audio still reset cleanly.
    assert "resetTransport(msg" in on_error


def test_practice_stop_holds_the_take_for_the_save_decision() -> None:
    """Stop finalizes the WAV into a held job (finalize: hold declared at
    start, labeled after the exercise); analysis runs only on Save, and
    nothing persists without one. The old discard-on-stop must not return."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'mode: "hold",' in source
    assert '"Practice — " + exercise.title : "Practice — free practice"' in source
    assert "state.client.stop();" in source
    assert "state.client.discard();" not in source
    # The real-take terminal still holds the job and finishes into the recap
    # (the guard above it covers only the cancelled-startup case).
    assert "state.heldJobId = jobId || null; finishSession();" in source
    # The held job travels with its recap and clears for the next take.
    assert "heldJobId: state.heldJobId," in source
    assert "state.heldJobId = null;" in source


def test_practice_save_submits_the_analysis_then_links_the_record() -> None:
    """Save = POST /jobs/{id}/analyze, then the practice record. The submit
    has three honest outcomes: linked (202, or a retried Save's 409 whose
    details.status says the job is already queued/analyzing/done), expired
    (404, or a 409 on an errored job — the record saves WITHOUT session_id
    and the note says the audio expired), or a retryable failure (the recap
    stays). A dangling session_id must never be written: it renders as 'no
    session' on Home, which would bury the expiry silently."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'fetch(api.analyzeHeldJob(s.heldJobId), { method: "POST" })' in source
    assert "if (r.status === 404) return { linked: false, expired: true };" in source
    assert "body.details && body.details.status" in source
    assert "queued: true, transcribing: true, analyzing: true, done: true" in source
    assert "session_id: outcome.linked ? s.heldJobId : null," in source
    assert '"Saved — the full analysis is running. "' in source
    assert "the take's audio had expired" in source
    # The old swallow-every-409 form must not come back.
    assert "r.status !== 409" not in source


def test_practice_save_sends_a_stable_record_id_per_recap() -> None:
    """A retried Save (the record POST landed but its response was lost) must
    re-send the SAME client-minted record_id so the server dedupes it into one
    row (#341). The id is minted once into the recap snapshot (finishSession),
    not at save time — otherwise each retry would carry a fresh id and the
    server would write a duplicate. saveSummary reads it back off the snapshot
    and includes it in the POST body."""
    source = (STATIC_DIR / "practice.js").read_text()

    # A dedicated id minter with a crypto.randomUUID primary and a fallback for
    # older/insecure-context browsers (both under the 64-char DTO cap).
    assert "function recordId()" in source
    assert "window.crypto.randomUUID()" in source

    # Minted once per recap, in finishSession, as part of lastSummary — before
    # resetTransport hands the surface back (so it belongs to this take only).
    finish = source[source.index("function finishSession") :]
    finish = finish[: finish.index("function discardSummary")]
    assert "recordId: recordId()," in finish
    assert finish.index("recordId: recordId()") < finish.index('resetTransport("Stopped.")')

    # saveSummary sends the snapshot's id (s.recordId), never a freshly minted
    # one — re-minting in saveSummary would defeat the retry dedupe.
    save = source[source.index("function saveSummary") :]
    save = save[: save.index("function loadTarget")]
    assert "record_id: s.recordId," in save
    assert "recordId()" not in save


def test_practice_saved_note_follows_the_analysis_to_its_end() -> None:
    """A linked save subscribes to the job's SSE stream and updates the note
    on done/error — otherwise a failed analysis reads as eternally
    'running' (no surface shows errored jobs)."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "function watchSavedAnalysis(jobId)" in source
    assert "window.vaJobEvents.watchJob(jobId" in source
    assert "if (outcome.linked) watchSavedAnalysis(s.heldJobId);" in source
    assert '"Saved — the full analysis is ready. "' in source
    assert '"Saved the summary — the full analysis failed. "' in source
    # Completion pings the surfaces that list the take — Home's merged card
    # stayed frozen in the unlinked state (no "Open in Studio") without it.
    assert "window.VocalAnalyzerHome.reload()" in source
    assert "window.VocalAnalyzerStudioLibrary.refresh()" in source
    # Native reconnect frames (no payload) are not failures. When the shared
    # watcher exhausts its cap, Practice probes once and reports every probe
    # outcome honestly instead of leaving the note stuck on "running".
    assert "if (info.transient) return;" in source
    assert "if (info.exhausted)" in source
    assert "probeAfterExhaustion();" in source
    # The probe is time-bounded (a hung request must not pin the note on
    # "checking…") and a 404 is terminal-gone, not the refresh hint. The
    # behavioral coverage of these outcomes lives in test_practice_watcher_js.py.
    assert "new AbortController()" in source
    assert "fetch(api.getJob(jobId), { signal: controller.signal })" in source
    assert "resp.status === 404" in source
    assert 'job.status === "done"' in source
    assert 'job.status === "error"' in source
    assert '"Saved — refresh Home or Studio to check the full analysis status. "' in source
    assert '"Saved the summary — the full analysis is no longer available. "' in source
    # Successive saves must not let a stale watcher clobber the current note:
    # the prior watcher is closed and a per-take generation token guards writes.
    assert "if (savedAnalysisWatcher) savedAnalysisWatcher.close();" in source
    assert "savedAnalysisToken += 1;" in source


def test_practice_discard_deletes_the_held_take() -> None:
    """Discard removes the held job's WAV server-side; a failed delete is
    logged loudly (the watchdog reaps it later) and never blocks the next
    take."""
    source = (STATIC_DIR / "practice.js").read_text()

    discard = source[source.index("function discardSummary") : source.index("function saveSummary")]
    assert "if (held) deleteHeldJob(held);" in discard
    assert "showGauges();" in discard
    # The shared delete helper (also the cancelled-startup path's) keeps the
    # loud-log/watchdog contract.
    helper_start = source.index("function deleteHeldJob")
    helper = source[helper_start : source.index("function discardSummary")]
    assert 'fetch(api.deleteSession(jobId), { method: "DELETE" })' in helper
    assert "r.status !== 404" in helper
    assert "console.error" in helper


def test_practice_owns_its_status_while_running() -> None:
    """The realtime client emits "Live preview running." right after start —
    Studio-preview vocabulary that used to overwrite "Listening…" for the whole
    take. Once the surface is running (or finishing) its own labels win; only
    pre-start transport hints may pass through."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "if (!state.running && !state.finishing) setStatus(msg)" in source
    # The finishing-only gate (which let the running-state hint leak) is gone.
    assert "if (!state.finishing) setStatus(msg)" not in source


def test_practice_status_dot_pulses_only_while_live() -> None:
    """The bar's green ping next to "Stopped." read as still recording — the
    dot starts idle, arms on session start, and idles again on teardown."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'ui.liveDot.classList.remove("idle")' in source
    assert 'ui.liveDot.classList.add("idle")' in source


def test_practice_save_failures_report_status_beside_the_button() -> None:
    """A failed save must keep its diagnostics (status + response body, at
    error severity) and report where the user is looking — under the Save
    button, not only the far-away status line. 4xx is a refusal, not a
    retryable hiccup, and the copy must not claim otherwise."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'new Error("save failed (" + r.status + "): " + body)' in source
    assert 'console.error("Practice save failed", err)' in source
    assert "err.status >= 400 && err.status < 500" in source
    assert "ui.saveError.textContent" in source
    # The recap clears the prior failure before the next attempt or take.
    assert source.count('ui.saveError.style.display = "none"') >= 2
    # The bare, diagnostics-free throw must not come back.
    assert 'throw new Error("save failed")' not in source


def test_practice_save_stores_the_exercise_title_snapshotted_at_stop() -> None:
    """PracticeRecordCreate.exercise is a free-form display label — the log
    should read "Pitch glide", not an internal library id. And it must be
    captured when the take ends (into lastSummary), not read at save time:
    the select re-enables while the recap is up, so changing it between Stop
    and Save must not relabel the finished session."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "exerciseTitle: exercise ? exercise.title : null" in source
    assert "exercise: s.exerciseTitle" in source
    assert "exercise: state.exercise || null" not in source
    # The snapshot happens in finishSession, before the select re-enables.
    finish = source[source.index("function finishSession") :]
    assert finish.index("exerciseTitle:") < finish.index('resetTransport("Stopped.")')


def test_practice_rail_describes_the_selected_exercise() -> None:
    """The transport select carries only the name; the rail's Exercise block
    shows the instruction copy (the library's summary) and tracks select
    changes — free practice gets honest no-scoring copy."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "function updateExerciseInfo()" in source
    assert "exercise.summary" in source
    # The change handler tracks the pick (and re-resolves the guided ladder +
    # feedback fade — covered by the ladder-truthfulness tests below).
    assert "state.exercise = e.target.value;" in source
    change = source[source.index("ui.exerciseSelect = el(") : source.index("ui.exerciseTitle")]
    assert "updateExerciseInfo();" in change
    # Free practice HAS scoring (the in-band tallies run on every take) —
    # the copy must not deny it; what free practice lacks is a set exercise.
    assert "no script, no set exercise" in source
    assert "no script, no scoring" not in source


def test_practice_targets_say_where_the_band_comes_from() -> None:
    """Each target row carries honest provenance: "your custom band" when a
    Settings override reshapes it, else the named goal profile — these bands
    never derive from a single reading, so the line must not claim one."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "function provenanceText(overridden, profileKey)" in source
    assert '"your custom band"' in source
    assert '"from your " + label + " profile"' in source
    # Both rows update from the same source of truth (prefs overrides + config
    # profile), and prefs edits re-render the line live.
    assert "provenanceText(!!overrides.pitch, state.goalProfile)" in source
    assert "provenanceText(!!overrides.resonance, state.goalProfile)" in source
    assert "updateProvenance(); // override edits change the band's provenance line" in source


def test_practice_session_stats_track_time_in_band_live() -> None:
    """The rail's THIS SESSION block counts dwell from the same packets the
    gauges render, per the active metric. Pitch in-band accumulates per voiced
    frame; resonance in-zone per packet while the settled estimate holds. Both
    shares derive from their own denominator (voiced / settled time), never wall
    time (which would punish pauses), and renderSessionStats picks the metric."""
    source = (STATIC_DIR / "practice.js").read_text()

    # Pitch dwell: per voiced frame in band — against the take's frozen bands
    # (takeBands), never the live profile pair a mid-take refresh can move.
    assert "state.inTargetS += frameS" in source
    assert "state.pitchScoredS += frameS" in source
    assert "var scoringBands = takeBands();" in source
    assert (
        'L.pitchState(scoredPitchF0, scoringBands.target.low, scoringBands.target.high) === "in"'
        in source
    )
    # Resonance dwell: voiced time while the rolling estimate is settled & in
    # zone — gated on voicing and a targeted band so it shares pitch's basis.
    assert "if (dispView.stable && voiced && scoringBands.resonanceTarget)" in source
    assert "state.resStableS += frameS" in source
    assert "state.resInTargetS += frameS" in source
    # A new take starts every counter fresh.
    assert "state.inTargetS = 0;" in source
    assert "state.pitchScoredS = 0;" in source
    assert "state.resStableS = 0;" in source
    assert "state.resInTargetS = 0;" in source


def test_practice_session_stats_are_labelled_per_metric() -> None:
    """The session stats name the metric they score (never a bare 'in target'):
    labels follow the active gauges via L.sessionMetric, and the recap reports
    the resonance zone only when a band was targeted and the estimate settled."""
    source = (STATIC_DIR / "practice.js").read_text()

    # Labels + values are driven by the per-metric cells helper, and "both" mode
    # shows pitch% + resonance% side by side (node-tested in sessionCells). The
    # cells' band gates read the take's frozen pair, not live profile state.
    assert "var cells = L.sessionCells(state.gaugeFields, {" in source
    assert "target: bands.target," in source
    assert "resonanceTarget: bands.resonanceTarget," in source
    assert "slots[i][1].textContent = cell.label" in source
    assert '"in target"' not in source  # the unattributed legacy label is gone
    # Switching gauges refreshes the labels immediately.
    assert "renderSessionStats(); // labels track the active metric" in source
    # The recap headline and cells are pitch-attributed; resonance is additive.
    assert '"% pitch in band"' in source
    assert '["pitch in band", Math.round(summary.percentInTarget) + "%"]' in source
    assert "if (takeBands().resonanceTarget && state.resStableS > 0) {" in source
    assert '"resonance in zone"' in source


def test_practice_resonance_readout_is_coarsely_rounded() -> None:
    """The resonance numeral rounds to 10 Hz (its live estimate's real spread is
    tens of Hz, so single-Hz digits would lie about precision); pitch keeps
    nearest-1 via the default step. The recap median rounds the same way. The
    per-gauge formatter (gaugeNumeralText) applies the step for the Hz unit and
    swaps to derived VTL cm when display.resonance_unit is vtl_cm."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "round: 10," in source
    assert "L.roundStep(value, def.round)" in source
    assert "g.hz.textContent = gaugeNumeralText(def, o.numeral)" in source
    assert "L.roundStep(summary.medianDispersion, 10)" in source


def test_practice_resonance_readout_honors_display_unit() -> None:
    """The resonance gauge honors display.resonance_unit: dispersion Hz by
    default, VTL cm (derived via vaSettingsLogic, one decimal) when picked. The
    numeral, unit label, band-edge numerals and the spoken live readout all read
    through the same unit-aware helpers so they can't drift apart."""
    source = (STATIC_DIR / "practice.js").read_text()

    # The derived cm value comes from the shared conversion, not a third copy.
    assert "SL.vtlCm(value)" in source
    assert 'state.resonanceUnit === "vtl_cm"' in source
    # Numeral, unit label and band-edge numerals are unit-aware.
    assert "gaugeUnitLabel(def)" in source
    assert "gaugeEdgeText(def, value)" in source
    # The spoken readout shares the visible numeral+unit.
    assert "L.ringReadout(g.def.title, numeral, gaugeUnitLabel(g.def)" in source
    # A Settings flip re-applies the unit to the built DOM without a rebuild.
    assert "applyResonanceUnit()" in source


def test_practice_gauges_have_an_info_tooltip() -> None:
    """Each gauge carries a lower-case-i info button whose hover/focus tooltip
    explains the metric, marker, band and colours. Built per gauge, so it works
    for pitch-only, resonance-only, or both; DOM is built without innerHTML."""
    source = (STATIC_DIR / "practice.js").read_text()

    # A focusable info button tied to a role=tooltip via aria-describedby.
    assert "function infoIcon()" in source
    assert 'class: "gauge-info"' in source
    assert '"aria-describedby": tipId' in source
    assert 'attrs: { role: "tooltip", id: tipId }' in source
    assert "text: def.info" in source
    # The icon is built from SVG primitives (no innerHTML).
    assert 'svgEl("circle"' in source


def test_practice_ring_labels_its_band_edges() -> None:
    """The ring shows WHERE the band sits, not just that one exists: band-edge
    Hz numerals render just outside the arc (R + 22) and hide with the band
    (a profile that targets nothing shows no stray numbers)."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "g.loLabel" in source and "g.hiLabel" in source
    assert "L.polar(CX, CY, R + 22, ang(value))" in source
    assert 'node.setAttribute("visibility", "hidden")' in source
    # The edge numerals render through the unit-aware formatter (Hz rounds to
    # the nearest integer; VTL cm is one decimal).
    assert "node.textContent = gaugeEdgeText(def, value)" in source
    assert "return String(Math.round(hz))" in source


def test_practice_renders_guided_session_in_the_transport_bar() -> None:
    """The guided session is built from the server session_plan through
    session-plan-logic.js and lives IN the transport bar: free practice is the
    default (exercise select + a "Today's session" entry pill), entering swaps
    the select for a compact stepper in the same slot (the old full-width card
    rail pushed the gauges below the fold), and the exit control returns to
    free practice."""
    source = (STATIC_DIR / "practice.js").read_text()

    # The controls are driven by the pure stage machine, not ad-hoc state.
    assert "var SP = window.vaSessionPlan;" in source
    assert "SP.normalizePlan(data && data.session_plan)" in source
    assert "SP.createSessionMachine(plan)" in source
    # A data-block wrapper so saved layouts / DOM tests can find it.
    assert '"data-block": "session_plan"' in source
    # Entry is explicit (machine.resume via the pill); the select and the
    # stepper swap in the same bar slot, so Start/Stop never move.
    assert "function enterGuidedSession()" in source
    assert "state.sessionMachine.resume();" in source
    assert 'ui.exerciseSelect.style.display = v.free ? "" : "none";' in source
    assert 'ui.stepper.style.display = v.free ? "none" : "";' in source
    # Prev/next arrows, progress pips, and the exit control (all buttons —
    # keyboard reachable), plus the advance-on-terminal wiring.
    assert "function stepStage(delta)" in source
    assert '"aria-label": "Previous stage"' in source
    assert '"aria-label": "Next stage"' in source
    assert 'class: "step-pip step-pip-" + s.status' in source
    assert "exit to free practice" in source
    assert "function switchToFreePractice()" in source
    assert "advanceStage()" in source
    # The old full-width rung rail must not come back.
    assert 'class: "stage stage-"' not in source


def test_practice_feedback_modes_persist_and_force_blind_on_carryover() -> None:
    """Guide/Glance/Blind is a segmented control persisted to
    surface_display.practice.feedback_mode; the effective mode is resolved
    through session-plan-logic (a carryover stage forces blind), and applied
    as data-fb on the practice main so CSS fades/hides the gauge zone."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "SP.resolveFeedbackMode(state.feedbackMode, effectiveStageKind())" in source
    assert 'ui.main.setAttribute("data-fb", effective)' in source
    # Persisted through the shared prefs store (optimistic), like the gauge
    # choice — and per FIELD: the PATCH body names only feedback_mode, so it
    # can never clobber a stored gender_coding (the server merges per field).
    assert (
        "P.patch({ surface_display: { practice: { feedback_mode: mode } } }, optimistic)"
        in source
    )
    # The old whole-object body (which reset gender_coding on a race) is gone.
    assert "gender_coding: (existing && existing.gender_coding)" not in source
    # The saved record carries the EFFECTIVE mode (carryover-forced blind —
    # whether the carryover came from the guided rung or a manual pick), not
    # the raw saved preference — the recap snapshot resolves it.
    assert (
        "feedbackMode: SP ? SP.resolveFeedbackMode(state.feedbackMode, effectiveStageKind())"
        in source
    )
    # The gauge zone / blind card the CSS toggles are present.
    assert 'class: "gauge-zone w-full"' in source
    assert 'class: "blind-card' in source
    # The selected pill mirrors the EFFECTIVE mode (a forced-blind stage
    # shows Blind pressed), never the saved mode it will return to.
    assert "var on = choice.key === effective;" in source
    # Blind veils every live pitch readout, not just the gauge zone: the
    # trace section and the session score cells hide with it (the tallies
    # keep accruing; the recap shows them after).
    css = Path("web/ui-src/input.css").read_text()
    assert '.va-practice[data-fb="blind"] section[data-block="trace"]' in css
    assert '.va-practice[data-fb="blind"] .session-cells' in css
    assert 'class: "session-cells rule mt-5 pt-5"' in source
    # handlePacket must stay mode-agnostic so tallies accrue in every mode: the
    # feedback mode never gates the sample accumulation.
    handle = source[source.index("function handlePacket") : source.index("function finishSession")]
    assert "state.feedbackMode" not in handle, "handlePacket must not branch on the feedback mode"
    assert "state.voicedS += frameS" in handle


def test_practice_renders_live_exercise_contour_from_packets() -> None:
    """packet.exercise (ExerciseFrameScore) drives a live contour strip for
    drill/phrase exercises: the target contour path, the observed trace, and a
    running on-contour percentage — the score frames were previously ignored."""
    source = (STATIC_DIR / "practice.js").read_text()

    # M9 split: contour ACCUMULATION runs per packet inside handlePacket (a
    # batched drain must count every frame's verdict or the on-contour %
    # undercounts); only the PAINT is coalesced into renderLive.
    assert "function ingestExerciseScore(score, gatedVoiced)" in source
    assert "function renderExerciseContour()" in source
    handle = source[source.index("function handlePacket") : source.index("function renderLive")]
    assert "ingestExerciseScore(packet.exercise, scoredPitchF0 != null)" in handle, (
        "contour tallying must stay per-packet and exclude gated/ambiguous pitch"
    )
    render_live_start = source.index("function renderLive")
    render_live = source[render_live_start : source.index("scheduleLiveRender = ")]
    assert "renderExerciseContour();" in render_live, "the contour paint rides the coalesced render"
    assert "ingestExerciseScore(" not in render_live, "renderLive must not tally (paint only)"
    assert "L.contourPath(exercise.targets" in source
    assert "L.onContourPercent(c.within, c.scored)" in source
    # Only drill/phrase exercises get a contour (warmup/carryover/free do not).
    assert 'exercise.stage_kind === "drill" || exercise.stage_kind === "phrase"' in source
    assert '"data-block": "exercise_contour"' in source
    # Resonance-metric exercises score against the dispersion range, not pitch.
    assert 'exercise.metric === "formant_dispersion_hz"' in source


def test_practice_recap_is_ear_first_and_wires_new_record_fields() -> None:
    """The recap leads with listen-back + self-rating, gates the numbers behind
    the rating (or an explicit reveal), and Save persists the guided-session
    record fields (self_rating / feedback_mode / stage_kind / plan_id)."""
    source = (STATIC_DIR / "practice.js").read_text()

    # Listen-back player points at the held take's audio.
    assert "api.getJobAudio(state.lastSummary.heldJobId)" in source
    # Rating gate: numbers blurred until rated or explicitly revealed.
    assert "function rateTake(n)" in source
    assert "function revealNumbers()" in source
    assert 'ui.numbersBlock.classList.remove("blurred")' in source
    assert 'ui.numbersBlock.classList.add("blurred")' in source
    # Save wires the new practice-record fields.
    for field in ("self_rating: state.selfRating", "feedback_mode: s.feedbackMode",
                  "stage_kind: s.stageKind", "plan_id: s.planId"):
        assert field in source, f"Save payload missing {field}"
    # Plan attribution rides the stage: a free-practice take (stage_kind null)
    # must not carry plan_id just because a plan exists today — the machine
    # boots free, so most takes are free.
    assert "planId: stageKind && state.plan ? state.plan.planId : null," in source
    # The delta compares against the user's loaded recent records (not internet numbers).
    assert "L.recentPercentAverage(state.practiceRecords" in source
    assert "L.percentDelta(summary.percentInTarget, recentAvg)" in source
    # External-focus cue card, copy from exercise.cue.
    assert 'data-block": "cue"' in source
    assert "ui.cueText.textContent = cue" in source


def test_practice_surface_emits_all_guided_data_blocks() -> None:
    """Integration wiring: the Practice surface emits every guided-session block
    alongside the existing ring/trace/summary blocks, so saved layouts and DOM
    tests can address each. New blocks are additive — the existing ones stay."""
    source = (STATIC_DIR / "practice.js").read_text()

    for block in (
        "session_plan",    # the guided ladder rail
        "ring",            # the live gauges (existing)
        "exercise_contour",  # the live contour score strip
        "cue",             # the external-focus cue card
        "trace",           # the live pitch trace (existing)
        "summary",         # the ear-first recap
    ):
        assert f'"data-block": "{block}"' in source, f"missing data-block: {block}"


def test_practice_session_panel_clears_when_the_recap_resolves() -> None:
    """The aside's THIS SESSION cells (and the trace) used to keep a resolved
    take's numbers until the next Start — a discarded take kept narrating
    "this session" indefinitely. The shared clearSessionPanel() wipe runs on
    Start (fresh story), on Discard, and on a successful Save."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "function clearSessionPanel()" in source
    clear = source[
        source.index("function clearSessionPanel()") : source.index("function start()")
    ]
    # The wipe covers the tallies, the summary samples, the trace, and the
    # rendered cells (renderSessionStats reads startMs to pick "—").
    for line in (
        "state.startMs = 0;",
        "state.voicedS = 0;",
        "state.pitchScoredS = 0;",
        "state.inTargetS = 0;",
        "state.resStableS = 0;",
        "state.pitchSamples = [];",
        "state.trace = [];",
        "renderTrace(null);",
        "renderSessionStats();",
    ):
        assert line in clear, f"clearSessionPanel is missing: {line}"
    # All three lifecycle sites run the wipe.
    assert source.count("clearSessionPanel();") == 3
    discard = source[
        source.index("function discardSummary()") : source.index("var savedAnalysisWatcher")
    ]
    assert "clearSessionPanel();" in discard
    save = source[source.index("function saveSummary()") :]
    assert "clearSessionPanel();" in save


def test_practice_gates_voicing_onsets_out_of_every_packet_consumer() -> None:
    """The first voiced frame after silence is junk more often than signal:
    every consumer in handlePacket (trace slot, dwell tallies, displays,
    summary samples) must read the gated verdict, not frame.voiced, and the
    gate must re-arm with the other per-take reducers."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "var voicingGate = L.createVoicingGate(2);" in source
    handle = source[source.index("function handlePacket") : source.index("function renderLive()")]
    assert "voicingGate.accept(!!frame.voiced)" in handle
    # No consumer bypasses the gate: the raw flag is read once, by the gate.
    assert handle.count("frame.voiced") == 1
    assert source.count("voicingGate.reset();") == 2  # start() + resetTransport()
    # The exercise-contour tally is a consumer too: the server scores from the
    # raw (ungated) frame, so the gate verdict travels into the ingest and a
    # refused pitch-metric frame drops its verdict and plots a gap.
    ingest_start = source.index("function ingestExerciseScore")
    ingest = source[ingest_start : source.index("function renderExerciseContour")]
    assert 'score.metric === "pitch_hz" && !gatedVoiced' in ingest


def test_practice_keeps_ambiguous_pitch_on_gauge_but_out_of_scoring() -> None:
    source = (STATIC_DIR / "practice.js").read_text()
    handle = source[source.index("function handlePacket") : source.index("function renderLive()")]

    assert "var pitchAmbiguous = L.pitchAmbiguous(frame);" in handle
    assert "var scoredPitchF0 = !pitchAmbiguous ? voicedF0 : null;" in handle
    # The display reducer receives the contextual reading so the gauge holds.
    assert "pitchDisplay.update(nowMs, voicedF0)" in handle
    # Every scoring/saved consumer receives the eligible reading instead.
    assert "state.trace.push(scoredPitchF0);" in handle
    assert "pitchCenter.update(nowMs, scoredPitchF0)" in handle
    assert "state.pitchScoredS += frameS;" in handle
    assert "state.pitchSamples.push(scoredPitchF0);" in handle
    assert "ingestExerciseScore(packet.exercise, scoredPitchF0 != null)" in handle


def test_practice_start_is_single_shot_through_the_startup_window() -> None:
    """`running` only flips true on the server's started ack, so a second Start
    click during the async startup window (mic permission + WS handshake) used
    to create a second RealtimeClient — two mic streams feeding the same
    reducers. The guard must cover the window with a `starting` flag, disable
    the button at click time, and settle the flag on every terminal path."""
    source = (STATIC_DIR / "practice.js").read_text()

    start = source.index("function start()")
    body = source[start : source.index("function stop()")]
    assert "if (state.running || state.starting || !window.RealtimeClient) return;" in body
    # The flag, the button, AND the exercise select flip before any async work
    # begins — the select used to stay live through the multi-second startup
    # window, so a pick there relabelled a take armed for the old exercise.
    guard = body.index("state.starting = true;")
    assert body.index("ui.startBtn.disabled = true;") > guard
    assert body.index("ui.exerciseSelect.disabled = true;") > guard
    assert body.index("clearSessionPanel();") > guard
    # Belt over braces: a programmatic change event during a take (the select
    # is disabled, so no user can fire one) is refused and resynced.
    change = source[source.index("ui.exerciseSelect = el(") : source.index("ui.exerciseTitle")]
    assert "if (state.running || state.starting || state.finishing)" in change
    assert "e.target.value = state.exercise;" in change
    # showGauges (called later in start()) must not re-enable the button
    # mid-startup, and both terminal paths settle the flag.
    assert "ui.startBtn.disabled = state.running || state.starting;" in source
    assert "state.running = true; state.starting = false;" in source
    reset = source.index("function resetTransport(")
    assert "state.starting = false;" in source[reset : source.index("function handlePacket(")]


def test_practice_stop_is_single_shot_through_the_finishing_window() -> None:
    """The stop round trip runs seconds, and a second impatient Stop click
    used to re-run the body — un-freezing the stoppedAtMs snapshot (the recap
    and the saved duration then inflate by the wait) and sending a duplicate
    stop control frame. The guard covers the window; the button locks at the
    click."""
    source = (STATIC_DIR / "practice.js").read_text()

    stop_body = source[source.index("function stop()") : source.index("function resetTransport(")]
    assert "if (!state.running || state.finishing || !state.client) return;" in stop_body
    lock = stop_body.index("state.finishing = true;")
    assert stop_body.index("ui.stopBtn.disabled = true;") > lock
    # The freeze happens once, inside the guarded body.
    assert stop_body.count("state.stoppedAtMs = Date.now();") == 1


def test_practice_save_and_discard_lock_together_while_a_save_is_in_flight() -> None:
    """A Discard click during an in-flight save advanced the ladder twice and
    deleted the held job out from under the analysis the save had just
    submitted. Both buttons lock on Save; a failed save re-opens both; a fresh
    recap re-arms both."""
    source = (STATIC_DIR / "practice.js").read_text()

    save = source[source.index("function saveSummary()") :]
    lock = save.index("ui.saveBtn.disabled = true;")
    assert save.index("ui.discardBtn.disabled = true;") > lock
    # The catch (retryable failure) re-enables both.
    fail = save.index('console.error("Practice save failed", err);')
    assert save.index("ui.saveBtn.disabled = false;", fail) > fail
    assert save.index("ui.discardBtn.disabled = false;", fail) > fail
    # finishSession arms a fresh recap with both buttons live.
    finish_start = source.index("function finishSession()")
    finish = source[finish_start : source.index("function recapDeltaText(")]
    assert "ui.saveBtn.disabled = false;" in finish
    assert "ui.discardBtn.disabled = false;" in finish


def test_practice_ladder_locks_and_manual_picks_switch_to_free() -> None:
    """Two guided-ladder truthfulness guards. (1) The rail is read-only while a
    take runs or a recap decision pends — a rung click mid-recap used to make
    Save mark the never-practiced rung done. (2) A manual exercise pick that
    diverges from the active rung drops to free practice, so a save can't
    record another stage's stage_kind/plan_id against it."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "function railLocked()" in source
    assert (
        "return state.running || state.starting || state.finishing || !!state.lastSummary;"
        in source
    )
    # Every machine entry point guards on the lock (stepper arrows, session
    # entry, exit-to-free), and the controls render disabled while locked.
    assert source.count("if (!state.sessionMachine || railLocked()) return;") == 3
    assert "ui.sessionEntryBtn.disabled = locked;" in source
    assert "ui.stepPrev.disabled = locked || v.activeIndex <= 0;" in source
    assert "ui.stepNext.disabled = locked || v.activeIndex >= v.stages.length - 1;" in source
    assert "ui.freePracticeLink.disabled = locked;" in source
    # The select's change handler switches the machine to free on a divergent
    # pick (outside a pending recap, whose advance must land on the practiced rung).
    change = source[source.index("ui.exerciseSelect = el(") : source.index("ui.exerciseTitle")]
    assert "state.sessionMachine.switchToFree();" in change
    assert "!state.lastSummary" in change


def test_practice_manual_carryover_pick_still_practices_blind() -> None:
    """Ear-first is part of what a carryover exercise IS: feedback forcing (and
    the recorded feedback_mode) resolve against the machine rung's kind OR the
    picked exercise's own stage_kind, while the recorded stage_kind stays
    machine-only so free-practice takes carry stage_kind: null."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "function effectiveStageKind()" in source
    assert "SP.resolveFeedbackMode(state.feedbackMode, effectiveStageKind())" in source
    assert "SP.stageForcesBlind(effectiveStageKind())" in source
    # The record's stage_kind still comes from the machine snapshot alone.
    finish_start = source.index("function finishSession()")
    finish = source[finish_start : source.index("function recapDeltaText(")]
    assert "var stageKind = activeStageKind();" in finish
    assert "stageKind: stageKind," in finish


def test_practice_never_scores_against_a_phantom_pitch_band() -> None:
    """A tracking-only profile returns targets.pitch = null, but the surface
    used to keep a hardcoded 145-175 default: the ring drew a band the user
    never set, verdicts/tallies scored against it, and Save recorded its edges
    plus a fabricated percentage. A null band must flow through every consumer,
    exactly like the resonance target already does."""
    source = (STATIC_DIR / "practice.js").read_text()

    # No hardcoded fallback band anywhere.
    assert "low: 145" not in source
    assert "target: null," in source
    # The tracking-only branch clears the band, not just the label.
    assert "state.target = null;" in source
    # Verdicts and dwell tallies gate on a real band (the take's frozen pair —
    # takeBands falls back to the live profile pair between takes).
    verdict = "return band ? L.pitchState(v, band.low, band.high) : null;"
    assert verdict in source
    handle = source[source.index("function handlePacket") : source.index("function renderLive()")]
    assert "scoringBands.target &&" in handle
    # The summary passes the nullable band through, and the recap copy has an
    # explicit band-less branch instead of a 0% headline.
    assert "takeTarget ? takeTarget.low : null," in source
    assert "No pitch band is targeted" in source
    # Save sends the band snapshotted at finish (nullable), never live state.
    assert "target_low: s.targetLow," in source
    assert "target_high: s.targetHigh," in source


def test_practice_stops_the_take_when_navigating_away() -> None:
    """Routing to another surface mid-take used to leave the microphone hot
    with no visible transport (the sticky bar lives inside #practice-view).
    Leaving now stops the take — the audio finalizes into a held job and the
    recap waits in the hidden view — while a startup-phase leave records the
    cancel intent BEFORE the client stop, so no terminal can mistake it."""
    source = (STATIC_DIR / "practice.js").read_text()

    handler = source[source.index('window.addEventListener("hashchange"') :]
    handler = handler[: handler.index("});") + 3]
    assert "if (isActive()) { activate(); return; }" in handler
    assert "state.client && (state.running || state.starting) && !state.finishing" in handler
    assert "stop();" in handler
    # The token precedes the stop: a started ack racing the stop clears
    # `starting`, so the intent must live somewhere the ack cannot erase.
    token = handler.index("state.cancelStartup = true;")
    assert handler.index("state.client.stop();") > token


def test_practice_startup_leave_cancels_instead_of_minting_a_recap() -> None:
    """A leave during the startup window used to reach onStopped like a real
    take: a phantom '0:00 practiced' recap the user had to Discard before
    Start unlocked. Every terminal now treats `starting` still set OR the
    cancelStartup token as a cancelled startup — the minted job (if any) is
    deleted and the transport resets; no recap, nothing to decide about. The
    token also covers the ack-crossing window where the server answers start
    before reading the stop: onStarted refuses to arm a cancelled startup,
    and the too-short error frame a zero-audio stop provokes resets with the
    cancel copy instead of blaming a recording that never existed."""
    source = (STATIC_DIR / "practice.js").read_text()

    start_body = source[source.index("function start()") : source.index("function stop()")]
    started = start_body.index("onStarted: function () {")
    assert "state.cancelStartup) return;" in start_body[started:]
    stopped = start_body.index("onStopped: function (jobId) {")
    cancel = start_body.index("if (state.starting || state.cancelStartup) {", stopped)
    assert start_body.index("if (jobId) deleteHeldJob(jobId);", cancel) > cancel
    assert start_body.index('resetTransport("Practice take cancelled.");', cancel) > cancel
    # finishSession only runs past the cancel guard, on the other terminals too.
    discarded = start_body.index("onDiscarded: function () {")
    assert "if (state.starting || state.cancelStartup) { resetTransport(" in start_body[discarded:]
    error = start_body.index("onError: function (msg) {")
    assert "if (state.cancelStartup) { resetTransport(" in start_body[error:]
    # The cancel path and Discard share one held-job delete (watchdog-backed).
    assert "function deleteHeldJob(jobId)" in source
    # The token is single-take: resetTransport retires it, start() refuses to
    # inherit one (onStarted would refuse to arm the fresh take).
    assert "state.cancelStartup = false;" in source


def test_practice_client_terminals_are_identity_guarded() -> None:
    """A superseded client's terminals can land arbitrarily late — the
    canonical case is a startup abandoned during the mic-permission prompt,
    whose getUserMedia rejection fires whenever the prompt resolves, possibly
    after a NEWER take started. Unguarded, that stale rejection reset the new
    take's transport under it: running=true with state.client null — a hot
    mic whose Stop (and leave-stop) were both dead. Every callback and the
    start-promise catch act only while THIS client is still state.client."""
    source = (STATIC_DIR / "practice.js").read_text()

    start_body = source[source.index("function start()") : source.index("function stop()")]
    # One identity check per callback and the start-promise catch: onStarted
    # folds its token check into the same guard; stopped/discarded/error/
    # status/catch carry the bare identity form.
    assert "if (state.client !== client || state.cancelStartup) return;" in start_body
    assert start_body.count("if (state.client !== client) return;") == 5
    # The client is captured in the closure and only then published.
    assert "var client = null;" in start_body
    assert "client = window.RealtimeClient.create({" in start_body
    assert "state.client = client;" in start_body
    assert "Promise.resolve(client.start(" in start_body


def test_practice_empty_take_discard_does_not_complete_a_rung() -> None:
    """Save hides for an empty take (no voiced audio), leaving Discard as the
    recap's only exit — and Discard advanced the ladder unconditionally, so
    an accidental Start/Stop marked a guided rung done that was never sung.
    A discarded REAL take still advances (practiced, not kept); an empty one
    only dismisses."""
    source = (STATIC_DIR / "practice.js").read_text()

    discard = source[source.index("function discardSummary()") :]
    discard = discard[: discard.index("\n  }") + 4]
    # The practiced check reads sampleCount BEFORE lastSummary is nulled.
    practiced = discard.index("state.lastSummary.summary.sampleCount > 0")
    assert discard.index("state.lastSummary = null;") > practiced
    assert "if (practiced) advanceStage();" in discard
    assert "advanceStage(); //" not in discard  # the unconditional form is gone


def test_practice_ladder_announces_session_completion() -> None:
    """view().complete existed but nothing consumed it — finishing every stage
    read as a silently dead session. The sidebar context carries the terminal
    copy in guided mode, and the entry pill wears the progress/complete tag in
    free mode."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "Session complete — every stage is done." in source
    assert "v.complete" in source
    assert '" · complete ✓"' in source


def test_practice_feedback_control_is_labeled() -> None:
    """Two unlabeled segmented controls sat side by side; nothing said which
    one fades the gauges (the prototype labels it "Feedback")."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'text: "Feedback" }' in source
