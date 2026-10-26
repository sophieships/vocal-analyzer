/*
 * The recap's one decision about a finished take: the ear-first self-rating, then Save or
 * Discard. Save creates the practice record from the take log, then submits the held analysis;
 * Discard deletes both.
 */
import { application } from '../application/bootstrap';
import { ApplicationError } from '../application/contracts';
import type { PracticeRecordCreate2 } from '../application/generated';
import { authErrorMessage } from '../shared/auth-fetch';
import { el, errorMessage } from '../shared/dom-helpers';
import { jobProgressText } from '../studio/status-region';
import type { TakeWriter } from '../storage/takes';
import { practiceTakeLog } from '../practice-take-log';
import { createTakeRecovery, TAKE_RECORD_DELETED } from '../worker/take-recovery';
import { registry } from './registry';
import { contextFields } from '../application/take-records';
import type { PracticeState, PracticeUI } from './types';

export interface RecapDecisionHost {
  state: PracticeState;
  ui: PracticeUI;
  /** The take log the current take writes, or null once the decision released it. */
  writer(): TakeWriter | null;
  releaseWriter(): void;
  /** The record fields the take log carries for the recap's take. */
  practice(): Partial<PracticeRecordCreate2>;
  setStatus(msg: string): void;
  clearSessionPanel(): void;
  showGauges(): void;
  advanceStage(): void;
  loadPracticeRecords(): void;
  watchSavedAnalysis(jobId: string): void;
}

export function createRecapDecision(host: RecapDecisionHost) {
  const { state, ui, setStatus } = host;
  // The take's record fields with every stopped module's fields null.
  const practice = () => registry.nullStopped(host.practice());
  let deciding = false;
  // Save cannot succeed again: a Save answered 409 and the record list holds the take, or the
  // user deleted the take's record.
  let saveClosed = false;

  // Ear-first self-rating (1–5): a native radio group, so assistive technology reads one
  // single choice and arrow keys move it. Picking only selects; "Show results" or "Skip
  // rating" shows the numbers and locks the rating, because a rating changed after the
  // numbers would be a different measurement.
  let picked: number | null = null;
  let ratingActions: HTMLDivElement;
  // A failed rating write reports here, beside the buttons, as Save failures do under Save.
  let ratingError: HTMLParagraphElement;
  // The headline's share in the band and the numbers block's contents: drawn only on reveal.
  let headlineShare = "";
  let renderNumbers = () => {};
  function ratingBlock() {
    ui.ratingDots = [];
    const legend = el("legend", { class: "font-600 w-full", text: "How close did that sound to the voice you're building?" });
    var dotsRow = el("div", { class: "flex flex-wrap items-center justify-center gap-2.5 mt-3" });
    // The scale's end words are drawn beside the dots and read as part of the end radios' names.
    const ends: Record<number, string> = { 1: "not yet", 5: "close" };
    dotsRow.appendChild(el("span", { class: "text-fog2 text-xs mr-1", text: ends[1], attrs: { "aria-hidden": "true" } }));
    [1, 2, 3, 4, 5].forEach(function (n) {
      var dot = el("input", { class: "sr-only",
        attrs: { type: "radio", name: "self-rating", value: String(n), "aria-label": n + " of 5" + (ends[n] ? ", " + ends[n] : "") },
        on: { change: function () { pickRating(n); } } });
      ui.ratingDots.push(dot);
      dotsRow.appendChild(el("label", { class: "rate-dot", children: [dot, el("span", { text: String(n), attrs: { "aria-hidden": "true" } })] }));
    });
    dotsRow.appendChild(el("span", { class: "text-fog2 text-xs ml-1", text: ends[5], attrs: { "aria-hidden": "true" } }));
    ui.showResultsBtn = el("button", { class: "btn-ghost rounded-xl px-4 min-h-9 text-sm", text: "Show results",
      attrs: { type: "button" }, on: { click: function () { showNumbers(picked, ui.showResultsBtn).catch(showRatingError); } } });
    ui.skipRatingBtn = el("button", { class: "btn-ghost rounded-xl px-4 min-h-9 text-sm", text: "Skip rating",
      attrs: { type: "button" }, on: { click: function () { clearPick(); showNumbers(null, ui.skipRatingBtn).catch(showRatingError); } } });
    ratingActions = el("div", { class: "flex flex-wrap items-center justify-center gap-3 mt-4", children: [ui.showResultsBtn, ui.skipRatingBtn] });
    ratingError = el("p", { class: "text-xs mt-3", style: "display:none;color:var(--rust)", attrs: { role: "alert" } });
    ui.ratingBlock = el("div", { class: "w-full text-center mt-6", children: [
      // min-w-0: a fieldset is at least as wide as its content, which would widen the page.
      el("fieldset", { class: "w-full min-w-0", children: [
        legend,
        el("p", { class: "text-fog2 text-xs mt-1", text: "by ear — before the numbers" }),
        dotsRow,
      ] }),
      ratingActions,
      ratingError,
    ] });
    return ui.ratingBlock;
  }

  // Select a rating and light the dots up to it; the numbers stay hidden.
  function pickRating(n: number) {
    picked = n;
    ui.showResultsBtn.disabled = false;
    ui.ratingDots.forEach(function (dot, i) { dot.parentElement!.classList.toggle("on", i < n); });
  }

  // Drop the pick: no dot looks chosen and Save saves no rating until the learner picks again.
  // Skip rating drops it before its write, so a failed write cannot leave the old pick for Save.
  function clearPick() {
    picked = null;
    (ui.ratingDots || []).forEach(dot => { dot.checked = false; dot.parentElement!.classList.remove("on"); });
  }

  // Write the final rating to the take log row, then show the numbers and lock the rating, so a
  // Save, its retry and recovery after a reload all send the same body. The rating cannot change
  // while the write runs; a failed write rejects, unlocks the rating and keeps the numbers
  // hidden. Save reaches this too, with no pressed button: Save moves focus itself.
  let revealing: Promise<void> | null = null;
  function showNumbers(rating: number | null, pressed: HTMLButtonElement | null): Promise<void> {
    if (ratingActions.hidden) return Promise.resolve();
    if (revealing) return revealing;
    // Show results or Skip rating hides itself, so focus moves on to the numbers it showed. A
    // failed write gives focus back to the button, which disabling it took away.
    ratingError.style.display = "none";
    setRatingDisabled(true);
    const writer = host.writer();
    revealing = (writer && state.take ? writer.update({ context: state.take, practice: { ...practice(), self_rating: rating } }) : Promise.resolve())
      .then(() => {
        state.selfRating = rating;
        ratingActions.hidden = true;
        ui.summaryHeadline.textContent += headlineShare;
        renderNumbers();
        veilTakeNumbers(false);
        if (pressed && ui.numbersBlock) ui.numbersBlock.focus();
      }, error => { setRatingDisabled(false); pressed?.focus(); throw error; })
      .finally(() => { revealing = null; });
    return revealing;
  }

  function showRatingError(error: unknown) {
    ratingError = showAlert(ratingError, errorMessage(error));
  }

  // Show a failure in a copy of the alert that replaces it. A screen reader announces an alert
  // when it is added; one hidden and shown again with the same text, within one frame, is not
  // announced again.
  function showAlert<T extends HTMLElement>(alert: T, text: string): T {
    const shown = alert.cloneNode(false) as T;
    shown.textContent = text;
    shown.style.display = "";
    alert.replaceWith(shown);
    return shown;
  }

  function setRatingDisabled(disabled: boolean) {
    ui.ratingDots.forEach(dot => { dot.disabled = disabled; });
    ui.skipRatingBtn.disabled = disabled;
    ui.showResultsBtn.disabled = disabled || picked === null;
  }

  // Reset the rating gate for a fresh recap: clear and unlock the rating, empty and hide the
  // numbers, from sight and from assistive technology, and show the headline without its share.
  // `render` draws the numbers when the rating or Skip rating reveals them.
  function resetRatingGate(headline: string, share: string, render: () => void) {
    state.selfRating = null;
    clearPick();
    saveClosed = false;
    ui.summaryHeadline.textContent = headline;
    headlineShare = share;
    renderNumbers = render;
    ui.recapScales.replaceChildren();
    ui.summaryStats.replaceChildren();
    ui.recapDelta.textContent = "";
    veilTakeNumbers(true);
    if (ratingError) ratingError.style.display = "none";
    (ui.ratingDots || []).forEach(function (dot) { dot.disabled = false; });
    if (ratingActions) ratingActions.hidden = false;
    if (ui.showResultsBtn) ui.showResultsBtn.disabled = true;
    if (ui.skipRatingBtn) ui.skipRatingBtn.disabled = false;
  }

  // The take's numbers: the recap's numbers block and the side panel's scores, duration, voiced
  // share and pitch trace. Veiled, they are blurred and inert, so assistive technology cannot
  // read them either.
  function veilTakeNumbers(veiled: boolean) {
    const nodes = [...ui.main.querySelectorAll('.session-cells, .practice-score, section[data-block="trace"]')];
    if (ui.numbersBlock) nodes.push(ui.numbersBlock);
    nodes.forEach(node => { node.classList.toggle("blurred", veiled); node.toggleAttribute("inert", veiled); });
  }

  function lockRecapDecision(locked: boolean) {
    deciding = locked;
    ui.discardBtn.disabled = ui.tryAgainBtn.disabled = locked;
    ui.saveBtn.disabled = locked || saveClosed;
  }

  // A 409 means the store holds a different body under this take's record id. When the record
  // list has that id, the take is saved and only its recap is left to clear.
  async function storedElsewhere(err: unknown, recordId: string) {
    if (!(err instanceof ApplicationError && err.status === 409)) return false;
    try { return (await application.listPracticeRecords()).items.some(record => record.id === recordId); }
    catch (error) { console.warn("Practice records could not be listed after a 409", error); return false; }
  }

  // Discard keeps the active rung: the user discards a take to do it again. A failure to
  // discard the take reports under the recap's buttons, in the alert Save failures use, and
  // gives focus back to the button pressed: Discard, or Try again, which discards first. The
  // teardown after it is the page's own work: a throw there is a page bug, left uncaught.
  async function discardSummary(pressed: HTMLButtonElement = ui.discardBtn) {
    if (deciding || !state.lastSummary) return false;
    const heldJobId = state.lastSummary.heldJobId;
    lockRecapDecision(true);
    ui.saveError.style.display = "none";
    const failure = await (async () => {
      const writer = host.writer();
      if (!writer) return;
      const recovery = createTakeRecovery(await practiceTakeLog(), (...args) => application.finalizeRecording(...args), application);
      await recovery.discardOwned(writer, heldJobId);
      host.releaseWriter();
    })().then(() => null, (error: unknown) => "Couldn't discard — " + errorMessage(error));
    lockRecapDecision(false);
    if (failure !== null) {
      // Focus first, as Save does, then the alert.
      pressed.focus();
      ui.saveError = showAlert(ui.saveError, failure);
      return false;
    }
    registry.call('onDiscard', state.take, state);
    state.lastSummary = null;
    veilTakeNumbers(false);
    host.clearSessionPanel();
    host.showGauges();
    return true;
  }

  function saveSummary() {
    if (deciding || !state.lastSummary) return;
    var s = state.lastSummary;
    lockRecapDecision(true);
    ui.saveError.style.display = "none";
    // A failed rating write reports beside the rating, as it does from Show results; any other
    // failure reports under Save. Either gives focus back to Save once Save is enabled again, or
    // to Discard when the failure leaves Save disabled.
    let ratingFailed = false, failure: string | null = null;
    (async () => {
      await showNumbers(picked, null).catch(error => { ratingFailed = true; throw error; });
      const log = await practiceTakeLog();
      const writer = host.writer()!;
      await writer.update({ context: state.take!, practice: { ...practice(), self_rating: state.selfRating }, ...(s.heldJobId ? { jobId: s.heldJobId } : {}) });
      // A module that stops during the save's later awaits loses its fields from the record it sends;
      // the fields the host lays over the take log's row stay the host's.
      const recovery = createTakeRecovery(log, (...args) => application.finalizeRecording(...args), { ...application,
        createPracticeRecord: body => application.createPracticeRecord({ ...registry.nullStopped(body),
          self_rating: state.selfRating, ...contextFields(state.take!) } as typeof body) });
      return recovery.saveOwned(writer);
    })().then(function ({ job_id, practice: saved }) {
      host.releaseWriter();
      s.heldJobId = job_id;
      if (!saved) throw new Error('The practice record was not saved.');
      registry.call('onSaved', saved, state);
      setStatus("Saved to your practice log.");
      // Hand the bay back to the gauges, ready for the next take, with a
      // quiet confirmation under the transport that says where the save went.
      ui.savedNoteText.textContent = "Saved. " + jobProgressText({ phase: "queued" }) + " ";
      host.watchSavedAnalysis(s.heldJobId);
      state.lastSummary = null;
      host.clearSessionPanel(); // the take lives in the log/saved note now, not the panel
      host.showGauges();
      host.advanceStage(); // move the ladder to the next rung after a saved take
      host.loadPracticeRecords(); // keep the recap delta fresh for the next take
      ui.savedNote.style.display = "";
    }).catch(async function (err: unknown) {
      console.error("Practice save failed", err);
      if (ratingFailed) { failure = errorMessage(err); return; }
      // The save deleted the analysis it made, which no record links; Discard clears the take.
      if (err instanceof ApplicationError && err.code === "practice_record_deleted") {
        saveClosed = true;
        failure = TAKE_RECORD_DELETED;
        return;
      }
      if (await storedElsewhere(err, s.recordId)) {
        saveClosed = true;
        failure = "Already saved — this take is in your practice log.";
        return;
      }
      // An auth refusal (401/403) is fixable — point at the key field instead
      // of blaming the session content. Other 4xx will fail identically
      // forever — don't tell the user to retry a request the server refused.
      // An error that never reached a server (the browser build's own store)
      // carries its own advice, such as reloading or freeing space.
      var status = err instanceof ApplicationError ? err.status : undefined;
      var serverFailure = status != null || (err instanceof ApplicationError && err.code === "NETWORK_ERROR");
      failure = authErrorMessage(status)
        || (status != null && status >= 400 && status < 500
          ? "The server refused this session (HTTP " + status + ") — it can't be saved as-is."
          : serverFailure
            ? "Couldn't save — check the server and try again."
            : "Couldn't save — " + errorMessage(err));
    }).finally(() => {
      lockRecapDecision(false);
      if (failure === null) return;
      // Focus first, as Show results does: a focus change cuts off speech already under way.
      // When Save stays disabled, Discard is the one action left.
      (saveClosed ? ui.discardBtn : ui.saveBtn).focus();
      if (ratingFailed) ratingError = showAlert(ratingError, failure);
      else ui.saveError = showAlert(ui.saveError, failure);
    });
  }

  // A module that stops while the recap is up loses its fields from the take log row too, which
  // recovery would save after a reload. A rating being written lands first, so the row keeps it.
  registry.onStop(async () => {
    await revealing?.catch(() => {});
    const writer = host.writer();
    if (writer && state.lastSummary) {
      // A missing row was saved or discarded: there is nothing left to rewrite.
      writer.update({ practice: { ...practice(), self_rating: state.selfRating } }).catch(error => {
        if (!(error instanceof ApplicationError && error.code === 'NOT_FOUND')) setStatus(errorMessage(error));
      });
    }
  });

  return { ratingBlock, resetRatingGate, save: saveSummary, discard: discardSummary };
}
