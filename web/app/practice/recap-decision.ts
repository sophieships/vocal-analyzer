/*
 * The recap's one decision about a finished take: the ear-first self-rating, then Save or
 * Discard. Save submits the held analysis and creates the practice record from the take log;
 * Discard deletes both.
 */
import { application } from '../application/bootstrap';
import { ApplicationError } from '../application/contracts';
import type { PracticeRecordCreate2 } from '../application/generated';
import { authErrorMessage } from '../auth-fetch';
import { el, errorMessage } from '../dom-helpers';
import { jobProgressText } from '../studio/status-region';
import { practiceTakeLog, type TakeWriter } from '../storage/takes';
import { createTakeRecovery, TAKE_RECORD_DELETED } from '../worker/live-capture';
import { registry } from './registry';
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
  let deciding = false;
  // Save cannot succeed again: a Save answered 409 and the record list holds the take, or the
  // user deleted the take's record.
  let saveClosed = false;

  // Ear-first self-rating (1–5). The numbers stay blurred until the user rates
  // OR explicitly asks to see them — the ear leads, and it is never forced.
  function ratingBlock() {
    ui.ratingDots = [];
    var dotsRow = el("div", { class: "flex items-center justify-center gap-2.5 mt-3" });
    dotsRow.appendChild(el("span", { class: "text-fog2 text-xs mr-1", text: "not yet" }));
    [1, 2, 3, 4, 5].forEach(function (n) {
      var dot = el("button", { class: "rate-dot", text: String(n),
        attrs: { type: "button", "aria-label": n + " of 5" },
        on: { click: function () { rateTake(n); } } });
      ui.ratingDots.push(dot);
      dotsRow.appendChild(dot);
    });
    dotsRow.appendChild(el("span", { class: "text-fog2 text-xs ml-1", text: "close" }));
    ui.ratingBlock = el("div", { class: "w-full text-center mt-6", children: [
      el("p", { class: "font-600", text: "How close did that sound to the voice you're building?" }),
      el("p", { class: "text-fog2 text-xs mt-1", text: "by ear — before the numbers" }),
      dotsRow,
      el("a", { class: "reset-link mt-3 inline-block", attrs: { href: "#", role: "button" },
        text: "show the numbers without rating",
        on: { click: function (e) { e.preventDefault(); revealNumbers(); } } }),
    ] });
    return ui.ratingBlock;
  }

  // Ear-first rating: record the 1–5 self-rating, light the dots up to it, and
  // reveal the numbers. The dots are disabled from the first Save attempt: the
  // rating is part of the take's identity, so a retry must send the same body.
  function rateTake(n: number) {
    state.selfRating = n;
    const writer = host.writer();
    if (writer && state.take) void writer.update({ context: state.take, practice: { ...host.practice(), self_rating: n } }).catch(error => setStatus(errorMessage(error)));
    ui.ratingDots.forEach(function (dot, i) { dot.classList.toggle("on", i < n); });
    revealNumbers();
  }

  // Reveal the objective numbers (un-blur). Reached by rating or by the explicit
  // "show the numbers" escape — the gate never forces a rating.
  function revealNumbers() {
    if (ui.numbersBlock) ui.numbersBlock.classList.remove("blurred");
  }

  // Reset the rating gate for a fresh recap: clear the rating, re-blur the
  // numbers, and dim and enable every dot.
  function resetRatingGate() {
    state.selfRating = null;
    saveClosed = false;
    if (ui.numbersBlock) ui.numbersBlock.classList.add("blurred");
    (ui.ratingDots || []).forEach(function (dot) { dot.classList.remove("on"); dot.disabled = false; });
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

  // Discard keeps the active rung: the user discards a take to do it again.
  async function discardSummary() {
    if (deciding || !state.lastSummary) return false;
    lockRecapDecision(true);
    try {
      const writer = host.writer();
      if (writer) {
        const recovery = createTakeRecovery(await practiceTakeLog(), (...args) => application.finalizeRecording(...args), application);
        await recovery.discardOwned(writer, state.lastSummary.heldJobId);
        host.releaseWriter();
      }
      registry.forEach(module => module.onDiscard?.(state.take, state));
      state.lastSummary = null;
      host.clearSessionPanel();
      host.showGauges();
      return true;
    } catch (error) { setStatus(errorMessage(error)); return false; }
    finally { lockRecapDecision(false); }
  }

  function saveSummary() {
    if (deciding || !state.lastSummary) return;
    var s = state.lastSummary;
    lockRecapDecision(true);
    ui.ratingDots.forEach(dot => { dot.disabled = true; });
    ui.saveError.style.display = "none";
    (async () => {
      const log = await practiceTakeLog();
      const writer = host.writer()!;
      await writer.update({ context: state.take!, practice: { ...host.practice(), self_rating: state.selfRating }, ...(s.heldJobId ? { jobId: s.heldJobId } : {}) });
      const recovery = createTakeRecovery(log, (...args) => application.finalizeRecording(...args), application);
      return recovery.saveOwned(writer);
    })().then(function ({ job_id, practice: saved }) {
      host.releaseWriter();
      s.heldJobId = job_id;
      if (!saved) throw new Error('The practice record was not saved.');
      registry.forEach(module => module.onSaved?.(saved, state));
      var retentionNote = saved.retention_dropped_count ? " Retention limit: " + saved.retention_dropped_count + " oldest practice record(s) removed." : "";
      setStatus("Saved to your practice log." + retentionNote);
      // Hand the bay back to the gauges, ready for the next take, with a
      // quiet confirmation under the transport that says where the save went.
      ui.savedNoteText.textContent = "Saved. " + jobProgressText({ phase: "queued" }) + " ";
      ui.retentionNote.textContent = retentionNote;
      host.watchSavedAnalysis(s.heldJobId);
      state.lastSummary = null;
      host.clearSessionPanel(); // the take lives in the log/saved note now, not the panel
      host.showGauges();
      host.advanceStage(); // move the ladder to the next rung after a saved take
      host.loadPracticeRecords(); // keep the recap delta fresh for the next take
      ui.savedNote.style.display = "";
    }).catch(async function (err: unknown) {
      console.error("Practice save failed", err);
      // The save deleted the analysis it made, which no record links; Discard clears the take.
      if (err instanceof ApplicationError && err.code === "practice_record_deleted") {
        saveClosed = true;
        ui.saveError.textContent = TAKE_RECORD_DELETED;
        ui.saveError.style.display = "";
        return;
      }
      if (await storedElsewhere(err, s.recordId)) {
        saveClosed = true;
        ui.saveError.textContent = "Already saved — this take is in your practice log.";
        ui.saveError.style.display = "";
        return;
      }
      // An auth refusal (401/403) is fixable — point at the key field instead
      // of blaming the session content. Other 4xx will fail identically
      // forever — don't tell the user to retry a request the server refused.
      // An error that never reached a server (the browser build's own store)
      // carries its own advice, such as reloading or freeing space.
      var status = err instanceof ApplicationError ? err.status : undefined;
      var serverFailure = status != null || (err instanceof ApplicationError && err.code === "NETWORK_ERROR");
      ui.saveError.textContent = authErrorMessage(status)
        || (status != null && status >= 400 && status < 500
          ? "The server refused this session (HTTP " + status + ") — it can't be saved as-is."
          : serverFailure
            ? "Couldn't save — check the server and try again."
            : "Couldn't save — " + errorMessage(err));
      ui.saveError.style.display = "";
    }).finally(() => lockRecapDecision(false));
  }

  return { ratingBlock, resetRatingGate, save: saveSummary, discard: discardSummary };
}
