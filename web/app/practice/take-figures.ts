/*
 * The take's figures on the Practice screen outside the recap's numbers block: the gauges' readouts
 * and live regions, the "This session" cells, the voiced share, the contour share, the input level
 * and the pitch trace. From Stop until the rating or Skip they hold no pitch, resonance or
 * percentage number (U1-03). They are emptied, not blurred: blurred text stays in the
 * accessibility tree.
 */
import * as L from '../practice-logic';
import { clock } from '../recordings-format';
import { setAttr, setText } from '../shared/dom-helpers';
import { renderExerciseContour } from './exercise-contour';
import type { PracticeState, PracticeUI } from './types';

export function createTakeFigures(host: { state: PracticeState; ui: PracticeUI; pitchBand(): L.Band | null }) {
  const { state, ui } = host;
  let held = false;

  // The "this session" cells score pitch per voiced frame against the target band whichever
  // gauges are showing: live resonance is not scored against a band (see
  // dispersionDisplay). The labels name the metric so the number is never an
  // unattributed "in the target band". Values stay neutral ("—") until a take has run.
  function renderSessionStats() {
    if (!ui.timeInTargetLabel) return;
    const cells = L.sessionCells({ inTargetS: state.inTargetS, pitchScoredS: state.pitchScoredS, target: host.pitchBand() });
    const slots = [[ui.timeInTargetText, ui.timeInTargetLabel], [ui.inTargetPctText, ui.inTargetLabel]];
    // Before a take the values stay "—" (no data yet); once running (or after
    // a take) they render the tallies.
    const live = state.running || state.startMs;
    cells.forEach(function (cell, i) {
      setText(slots[i][1], cell.label);
      if (held) { setText(slots[i][0], ""); return; }
      if (!live) { setText(slots[i][0], "—"); return; }
      if (cell.timeS != null) setText(slots[i][0], clock(cell.timeS) ?? "—");
      else setText(slots[i][0], cell.pct == null ? "—" : cell.pct + "%");
    });
  }

  function renderTrace(color: string | null) {
    if (held) { setAttr(ui.trace, "d", ""); return; }
    const range = L.pitchRange(host.pitchBand());
    setAttr(ui.trace, "d", L.tracePath(state.trace, range.min, range.max, 600, 140));
    if (color) setAttr(ui.trace, "stroke", color);
  }

  // Every gauge idle, with its spoken readout and that readout's throttle cleared.
  function idleGauges() {
    state.gauges.forEach(function (g) {
      g.renderIdle("Ready");
      g._lastReadout = "";
      g._lastReadoutMs = 0;
      if (g.live) g.live.textContent = "";
    });
  }

  // Stop, or a take the server ends: empty every holder until the rating or Skip.
  function hold() {
    held = true;
    idleGauges();
    [ui.timeInTargetText, ui.inTargetPctText, ui.voicedText, ui.voicedUnit, ui.contourPct, ui.levelBarText]
      .forEach(function (node) { setText(node, ""); });
    ui.clipText.textContent = "no clipping";
    setAttr(ui.trace, "d", "");
  }

  // The rating or Skip shows the take's figures beside the recap again.
  function show() {
    if (!held) return;
    held = false;
    const voicedPct = state.lastSummary ? L.voicedPercent(state.voicedS, state.lastSummary.duration) : null;
    setText(ui.voicedText, voicedPct == null ? "—" : String(Math.round(voicedPct)));
    setText(ui.voicedUnit, "%");
    renderSessionStats();
    renderExerciseContour(state.contour, ui);
    renderTrace(null);
  }

  return { held: () => held, release() { held = false; }, renderSessionStats, renderTrace, idleGauges, hold, show };
}
