/*
 * The recap's numbers block: the median scales, band share, adherence and voiced time, and the
 * comparison line. They are worked out at Stop and drawn only when the rating or Skip rating
 * reveals them, so the veiled block carries no number the rating could lean on (U1-03).
 */
import type * as L from '../practice-logic';
import { el } from '../shared/dom-helpers';
import { recapComparisonText } from './recap-comparison';
import { recapScales } from './recap-scales';
import type { Exercise, PracticeState, PracticeUI, Recap } from './types';

export function recapNumbers(ui: PracticeUI, state: PracticeState, recap: Recap, takeExercise: Exercise | null,
  loadFailed: boolean, voicedTime: string, bands: { target: L.Band | null; resonanceTarget: L.Band | null }) {
  const summary = recap.summary;
  const bandLabel = takeExercise && takeExercise.metric === "formant_dispersion_hz" ? "live resonance in the target band" : "pitch in the target band";
  const percent = summary.percentInTarget == null ? null : Math.round(summary.percentInTarget) + "%";
  // Pitch target-band % when a band was targeted; a band-less take keeps the medians only. Live
  // resonance is never scored against the profile's resonance band; only an enabled resonance
  // exercise scores it, against that exercise's own band.
  const stats: string[][] = [];
  if (percent !== null) stats.push([bandLabel, percent]);
  if (recap.exerciseAdherence != null) stats.push(["exercise adherence", recap.exerciseAdherence + "%"]);
  else if (recap.exerciseReason) stats.push(["exercise adherence", recap.exerciseReason]);
  stats.push(["voiced time", voicedTime]);
  const delta = recapComparisonText(state, summary.percentInTarget, takeExercise, loadFailed);
  return {
    /** The headline's share in the band, appended on reveal. */
    share: percent === null ? "" : " · " + percent + " " + bandLabel,
    render() {
      ui.recapScales.replaceChildren(...recapScales({ ...summary, pitchBand: bands.target, margins: state.targets.near_margins,
        resonanceBand: takeExercise?.metric === "formant_dispersion_hz" ? bands.resonanceTarget : null, resonanceUnit: state.resonanceUnit }));
      ui.summaryStats.replaceChildren(...stats.map(([label, value]) => el("div", { children: [
        el("div", { class: "mono text-2xl font-600", text: value }),
        el("div", { class: "kicker justify-center mt-1.5", text: label }),
      ] })));
      ui.recapDelta.textContent = delta;
    },
  };
}
