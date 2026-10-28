/*
 * The practice cockpit's hero: the gauge bay beside the aside's exercise, bands and session
 * cells, and the live pitch trace below it.
 */
import { el, svgEl } from '../shared/dom-helpers';
import { FREE_PRACTICE_COPY } from './session-ladder';
import type { PracticeSurface } from './surface';
import type { PracticeUI } from './types';

export function buildAsideHandles(ui: PracticeUI) {
  ui.exerciseTitle = el("h2", { class: "text-xl font-700 leading-snug", text: "Free practice" });
  ui.exerciseCopy = el("p", { class: "text-sm text-fog mt-2 leading-relaxed", text: FREE_PRACTICE_COPY });
  ui.pitchProvenance = el("span", { text: "from your goal profile" });
  ui.resProvenance = el("span", { text: "from your goal profile" });
  ui.timeInTargetText = el("div", { class: "mono text-2xl font-600", text: "—" });
  ui.inTargetPctText = el("div", { class: "mono text-2xl font-600", text: "—" });
  // Neutral "—" until loadTarget() resolves: the aside must not assert a
  // band it hasn't loaded yet (state.target starts null — there is no
  // fallback band anywhere on this surface).
  ui.targetText = el("span", { class: "mono text-fog", text: "—" });
  ui.resTargetText = el("span", { class: "mono text-fog", text: "—" });
  ui.voicedText = el("span", { class: "mono text-sm font-600", text: "—" });
  ui.durationText = el("span", { class: "mono", text: "0:00" });
  // Input level renders as a live meter + clipping caption (prototype);
  // the strip keeps a humanized text twin ("waiting for input" until a
  // signal arrives — never raw "-inf dBFS").
  ui.levelFill = el("i", { style: "width:0%" });
  ui.levelBar = el("div", { class: "bar live mt-2", children: [ui.levelFill] });
  ui.clipText = el("div", { class: "text-xs text-fog2 mt-1.5", text: "no clipping" });
  // Empty while idle — "Ready · waiting for input" would say nothing twice;
  // handlePacket fills it ("Listening · −13.9 dBFS") once audio flows.
  ui.levelBarText = el("span", { text: "" });
  ui.trace = svgEl("path", { fill: "none", stroke: "var(--azure)", "stroke-width": "2", "stroke-linecap": "round", d: "" });
}

function scoreCell(label: string, valueNode: HTMLElement) {
  return el("div", { class: "score-cell px-4", children: [
    el("div", { class: "kicker", text: label }),
    el("div", { class: "mt-1.5 text-sm font-600", children: [valueNode] }),
  ] });
}

function buildAside(surface: PracticeSurface) {
  const { ui } = surface;
  return el("aside", { class: "practice-aside", children: [
    // The exercise the user picked, with its instruction copy (the
    // select in the transport carries only the name) — prototype's
    // EXERCISE block.
    el("p", { class: "kicker mb-3", text: "Exercise" }),
    ui.exerciseTitle,
    ui.exerciseCopy,
    // Guided-session context (the plan title, where this stage sits, and
    // the server's rationale) — the bar's stepper stays compact, so the
    // narrative lives here beside the exercise it applies to.
    ui.sessionContext = el("p", {
      class: "text-xs text-fog2 mt-3 leading-relaxed",
      style: "display:none",
      text: "",
    }),
    el("div", { class: "rule mt-5 pt-5", children: [
      el("div", { class: "set-label", text: "Goal band" }),
      el("p", { class: "font-600 mt-1", children: [ui.targetText] }),
      el("p", { class: "text-xs text-fog2 mt-1.5", children: [
        ui.pitchProvenance,
        document.createTextNode(" · "),
        el("a", { class: "edit-pencil", text: "edit target", attrs: { href: "#settings" } }),
      ] }),
    ] }),
    // Symmetrical with pitch: the target band (not a live readout — the
    // gauges carry live values) plus the same Settings affordance. The
    // live estimator is not yet comparable to this offline band (#561),
    // so nothing on this surface scores live resonance against it, and
    // this is the one place that says so.
    el("div", { class: "rule mt-5 pt-5", children: [
      ui.resTargetLabel = el("div", { class: "set-label", text: "Resonance target · formant dispersion" }),
      el("p", { class: "font-600 mt-1", children: [ui.resTargetText] }),
      el("p", { class: "text-xs text-fog2 mt-1.5", children: [
        ui.resProvenance,
        document.createTextNode(" · "),
        el("a", { class: "edit-pencil", text: "edit target", attrs: { href: "#settings" } }),
      ] }),
      el("p", {
        class: "text-xs text-fog2 mt-1.5",
        text: "Live resonance is not yet comparable to the Studio target, so Practice shows it without a band or score.",
      }),
    ] }),
    surface.targetSketch.build(),
    // Live session stats (prototype's THIS SESSION block): dwell time in
    // the target band and the share of pitch inside it — derived from the streaming packets.
    // The labels name the metric (renderSessionStats), so the numbers
    // follow whichever gauges are active rather than always meaning pitch.
    // .session-cells lets blind mode veil these live scores (input.css).
    el("div", { class: "session-cells rule mt-5 pt-5", children: [
      el("p", { class: "kicker mb-4", text: "This session" }),
      el("div", { class: "grid grid-cols-2", children: [
        el("div", { class: "score-cell pr-4", children: [
          ui.timeInTargetText,
          ui.timeInTargetLabel = el("div", { class: "kicker mt-1.5", text: "time in pitch band" }),
        ] }),
        el("div", { class: "score-cell pl-4", children: [
          ui.inTargetPctText,
          ui.inTargetLabel = el("div", { class: "kicker mt-1.5", text: "pitch in the target band" }),
        ] }),
      ] }),
    ] }),
    el("div", { class: "practice-score grid grid-cols-3 mt-6", children: [
      scoreCell("duration", ui.durationText),
      el("div", { class: "score-cell px-4", children: [
        el("div", { class: "kicker", text: "voiced" }),
        el("div", { class: "mt-1.5", children: [
          ui.voicedText,
          ui.voicedUnit = el("span", { class: "text-xs text-fog2 ml-1", text: "%" }),
        ] }),
      ] }),
      el("div", { class: "score-cell px-4", children: [
        el("div", { class: "kicker", text: "input" }),
        ui.levelBar,
        ui.clipText,
      ] }),
    ] }),
  ] });
}

export function buildHero(surface: PracticeSurface) {
  const { ui } = surface;
  return el("section", { class: "reveal practice-hero rule pt-5 pb-5", attrs: { "data-block": "ring" }, children: [
    el("div", { class: "grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-y-8 lg:gap-x-12", children: [
      el("div", { class: "flex flex-col items-center justify-center lg:pr-12 lg:border-r", style: "border-color:var(--line)", children: [
        ui.gaugePanel,
        ui.recapPanel,
        ui.savedNote,
      ] }),
      buildAside(surface),
    ] }),
  ] });
}

export function buildTraceSection(ui: PracticeUI) {
  return el("section", { class: "reveal rule pt-4 pb-5", attrs: { "data-block": "trace" }, children: [
    el("div", { class: "flex items-center justify-between mb-3", children: [
      el("p", { class: "kicker", text: "Live pitch trace" }),
      el("span", { class: "text-[.62rem] text-fog2", text: "uncertain pitch gaps · last 8 s" }),
    ] }),
    (function () {
      // Height comes from .practice-trace (a viewport clamp) — with
      // preserveAspectRatio:none the trace stretches, so short laptop
      // viewports trade trace height for a no-scroll surface.
      var s = svgEl("svg", { viewBox: "0 0 600 140", class: "w-full practice-trace", preserveAspectRatio: "none" });
      s.appendChild(svgEl("line", { x1: "0", y1: "70", x2: "600", y2: "70", stroke: "var(--line)", "stroke-width": "1" }));
      s.appendChild(ui.trace);
      return s;
    })(),
  ] });
}

export function buildGoalChoice(ui: PracticeUI) {
  ui.goalChoice = el("section", { class: "max-w-[1180px] mx-auto px-6 pt-8 pb-8", style: "display:none",
    attrs: { "aria-labelledby": "practice-goal-heading" }, children: [
      el("h1", { class: "text-[1.7rem] font-700 tracking-tight", text: "Choose your goal",
        attrs: { id: "practice-goal-heading" } }),
      ui.goalChoiceButtons = el("div", { class: "flex flex-wrap gap-3 mt-5" }),
      ui.goalChoiceError = el("p", { class: "text-sm mt-3", attrs: { role: "alert" } }),
    ] });
}
