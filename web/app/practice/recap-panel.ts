/*
 * The recap panel that replaces the gauges in the hero after Stop. Read order matches decision
 * order: headline, the numbers, then the one decision this state holds — Save or Discard. It takes
 * focus when Review the take opens it after an interruption, so it is focusable from script.
 */
import { el } from '../shared/dom-helpers';
import type { createRecapDecision } from './recap-decision';
import type { PracticeUI } from './types';

export function buildRecap(ui: PracticeUI, decision: ReturnType<typeof createRecapDecision>, startTake: () => void) {
  ui.summaryHeadline = el("p", { class: "text-xl font-700 leading-snug mt-2", text: "" });
  // Why a poor take was poor, shown above the blurred numbers so it reads
  // before the decision.
  ui.takeQualityNote = el("p", { class: "text-sm mt-2 leading-relaxed", style: "display:none;color:var(--rust)" });
  // Listen-back: the held take's own audio (GET /jobs/{id}/audio). Native
  // controls keep it accessible; the block hides when the take wasn't held
  // (a connection drop leaves no audio, so the recap degrades to numbers).
  ui.recapAudio = el("audio", { class: "w-full mt-3", attrs: { controls: "", preload: "none" },
    // With preload=none a 404 (the held take expired and was reaped) only
    // surfaces when the user presses play — swap the dead native player for
    // an honest note instead of a browser-generic error.
    on: { error: function () {
      if (!ui.recapAudio.getAttribute("src")) return; // src cleared, not a load failure
      ui.recapAudio.style.display = "none";
      ui.recapAudioGone.style.display = "";
    } } });
  ui.recapAudioGone = el("p", { class: "text-fog2 text-sm mt-3", style: "display:none",
    text: "The take's audio is no longer available to play back." });
  ui.recapPlayer = el("div", { class: "recap-player w-full", style: "display:none", children: [
    el("p", { class: "kicker justify-center mb-2", text: "Listen back first" }),
    ui.recapAudio,
    ui.recapAudioGone,
  ] });
  // The numbers, blurred and empty until rated/skipped; recap-numbers.ts fills them on reveal.
  ui.summaryStats = el("div", { class: "w-full grid grid-cols-2 gap-x-10 gap-y-7 mt-5 text-center" });
  ui.recapDelta = el("p", { class: "text-fog2 text-sm mt-4 leading-relaxed", text: "" });
  // tabindex -1: Show results and Skip rating hide themselves and move focus here. inert: while
  // blurred, assistive technology cannot read the numbers either.
  ui.numbersBlock = el("div", { class: "recap-numbers blurred w-full mt-6", attrs: { tabindex: "-1", inert: "" }, children: [
    el("p", { class: "kicker justify-center mb-3", text: "Now the numbers" }),
    ui.recapScales = el("div", { class: "recap-scales w-full grid gap-6" }),
    ui.summaryStats,
    ui.recapDelta,
    ui.recapNumbers = el("div", { class: "w-full" }),
  ] });
  ui.saveBtn = el("button", { class: "btn-amber rounded-xl px-5 min-h-10 py-2 text-sm", text: "Save and analyze", attrs: { type: "button" }, on: { click: decision.save } });
  ui.discardBtn = el("button", { class: "btn-ghost rounded-xl px-4 min-h-10 py-2 text-sm", text: "Discard", attrs: { type: "button" }, on: { click: () => decision.discard() } });
  // Try again discards the take, then starts the next one.
  ui.tryAgainBtn = el("button", { class: "btn-amber rounded-xl px-5 min-h-10 py-2 text-sm", text: "Try again", attrs: { type: "button" }, style: "display:none",
    on: { click: async () => { if (await decision.discard(ui.tryAgainBtn)) startTake(); } } });
  // The row wraps and each button grows with its label, so a large text size never pushes a
  // label out of its button.
  ui.summaryActions = el("div", { class: "flex flex-wrap items-center justify-center gap-3 mt-8", children: [ui.discardBtn, ui.saveBtn, ui.tryAgainBtn] });
  // Saving a take in a guided session also advances the ladder; say so.
  ui.saveHint = el("p", { class: "text-fog2 text-xs mt-3", style: "display:none", text: "Saving files this take and moves you to the next stage." });
  // Save and Discard failures report here, under the buttons the user just clicked —
  // the top-bar status line is across the page and easy to miss. An alert, so it is announced.
  ui.saveError = el("p", { class: "text-xs mt-3", style: "display:none;color:var(--rust)", attrs: { role: "alert" } });
  return el("div", { class: "w-full flex flex-col items-center text-center", attrs: { "data-block": "summary", tabindex: "-1" }, style: "display:none", children: [
    el("p", { class: "kicker justify-center mb-2", text: "Take recap" }),
    ui.summaryHeadline,
    ui.recapHeadline = el("div", { class: "w-full" }),
    ui.takeQualityNote,
    ui.recapPlayer,
    decision.ratingBlock(),
    ui.numbersBlock,
    ui.recapAfterNumbers = el("div", { class: "w-full" }),
    ui.summaryActions,
    ui.saveHint,
    ui.saveError,
  ] });
}
