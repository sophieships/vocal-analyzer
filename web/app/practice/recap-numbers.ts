/*
 * The recap's numbers (S12): the median pitch as a Standing, the stat cells and the comparisons.
 * They are worked out at Stop and built only when the rating or Skip reveals them; until then
 * none of them is in the page (#932).
 */
import { delta } from '../components/delta';
import { statCell } from '../components/stat-cell';
import type * as L from '../practice-logic';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { STEPPING_KINDS, anchorSource } from './adaptive-target';
import { recapDeltas } from './recap-comparison';
import { recapScales } from './recap-scales';
import { resonanceText } from './resonance-unit';
import type { Exercise, PracticeState, PracticeUI, Recap } from './types';

const percent = (value: number) => Math.round(value) + ' %';

/** The exercise's own share: on the path for a moving contour, on the target for a held one. */
function exerciseCell(recap: Recap, exercise: Exercise) {
  const path = (exercise.targets?.length ?? 0) > 1;
  const unit = exercise.tolerance_unit === 'cents' ? 'cents' : 'Hz';
  return {
    where: path ? 'on the contour' : 'on the target',
    cell: statCell({ label: path ? 'On the contour' : 'On the target',
      value: recap.exerciseAdherence == null ? '—' : percent(recap.exerciseAdherence),
      caption: recap.exerciseAdherence == null ? recap.exerciseReason ?? 'not scored'
        : 'within ' + exercise.tolerance + ' ' + unit + ' of the ' + (path ? 'path' : 'target') }),
  };
}

/** Where the band the take was scored on came from, in the glossary's interface copy (#954). */
function targetSource(state: PracticeState, exercise: Exercise | null, band: L.Band | null) {
  if (!band) return null;
  const range = Math.round(band.low) + '–' + Math.round(band.high) + ' Hz';
  if (!exercise) return 'Goal band, ' + range;
  const anchor = state.take?.target.anchor_hz;
  const from = exercise.metric === 'pitch_hz' && anchor != null && STEPPING_KINDS.includes(exercise.kind)
    ? '. ' + anchorSource(state.take!.target.anchor_source, anchor) : '';
  return "This exercise's target, about " + range + from;
}

export function recapNumbers(ui: PracticeUI, state: PracticeState, recap: Recap, takeExercise: Exercise | null,
  loadFailed: boolean, durationS: number, bands: { target: L.Band | null; resonanceTarget: L.Band | null }) {
  const summary = recap.summary;
  const resonanceBand = takeExercise?.metric === 'formant_dispersion_hz' ? bands.resonanceTarget : null;
  return function render() {
    const cells: HTMLElement[] = [];
    if (summary.percentInTarget != null) cells.push(statCell({ label: 'Time in your band', value: percent(summary.percentInTarget), caption: 'of voiced time' }));
    const exercise = takeExercise && (recap.exerciseAdherence != null || recap.exerciseReason) ? exerciseCell(recap, takeExercise) : null;
    if (exercise) cells.push(exercise.cell);
    // Live resonance has no band outside a resonance exercise, so it is a stat cell, never a scale (#662).
    if (!resonanceBand && summary.medianDispersion != null) cells.push(statCell({ label: 'Resonance', metric: 'resonance',
      value: resonanceText(summary.medianDispersion, state.resonanceUnit), caption: 'live estimate, no band' }));
    cells.push(statCell({ label: 'Voiced time', value: clock(state.voicedS) ?? '0:00', caption: 'of ' + (clock(durationS) ?? '0:00') }));
    const source = targetSource(state, takeExercise, takeExercise?.metric === 'formant_dispersion_hz' ? resonanceBand : bands.target);
    ui.recapScales.replaceChildren(...recapScales({ ...summary, pitchBand: bands.target, margins: state.targets.near_margins,
      resonanceBand, resonanceUnit: state.resonanceUnit }), ...(source ? [el('p', { class: 'va-caption', text: source })] : []));
    ui.summaryStats.replaceChildren(...cells);
    ui.recapDelta.replaceChildren(...recapDeltas(state, takeExercise, loadFailed, exercise?.where ?? 'on the contour').map(delta));
  };
}
