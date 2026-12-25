/*
 * The recap's numbers (S12; PRACTICE-SCREENS.md §Recap): the pitch Standing with its comparison and
 * the band it was read against, the stat cells, and Pitch through the take. They are worked out at
 * Stop and built only when the rating or Skip reveals them; until then none of them is in the page.
 */
import { delta } from '../components/delta';
import { PLACEHOLDER } from '../components/live-gauge';
import { speechDetails } from '../speech-details';
import { statCell } from '../components/stat-cell';
import * as L from '../practice-logic';
import { clock } from '../recordings-format';
import * as SL from '../settings-logic';
import { el } from '../shared/dom-helpers';
import { STEPPING_KINDS, anchorSource } from './adaptive-target';
import { recapDeltas } from './recap-comparison';
import { recapLane } from './recap-lane';
import { recapScales } from './recap-scales';
import { bandText } from './band-line';
import { pitchRangeName } from './goal-bands';
import type { Exercise, PracticeState, PracticeUI, Recap } from './types';

const percent = (value: number) => Math.round(value) + '%';

/** The exercise's own share: on the path for a moving contour, on the target for a held one. */
function exerciseCell(recap: Recap, exercise: Exercise) {
  const path = (exercise.targets?.length ?? 0) > 1;
  const unit = exercise.tolerance_unit === 'cents' ? 'cents' : 'Hz';
  return {
    where: path ? 'on the contour' : 'on the target',
    cell: statCell({
      label: path ? 'On the contour' : 'On the target',
      value: recap.exerciseAdherence == null ? '—' : percent(recap.exerciseAdherence),
      caption:
        recap.exerciseAdherence == null
          ? (recap.exerciseReason ?? 'not scored')
          : 'within ' + exercise.tolerance + ' ' + unit + ' of the ' + (path ? 'path' : 'target'),
    }),
  };
}

/** Under the Standing: the band the take was read against and where it came from, or why there is none. */
function standingCaption(
  state: PracticeState,
  exercise: Exercise | null,
  band: L.Band | null,
  loadFailed: boolean
) {
  if (band) {
    const range = bandText(band);
    if (!exercise) return 'The median of the take, measured against your band, ' + range + '.';
    const anchor = state.take?.target.anchor_hz;
    const from =
      exercise.metric === 'pitch_hz' && anchor != null && STEPPING_KINDS.includes(exercise.kind)
        ? '. ' + anchorSource(state.take!.target.anchor_source, anchor)
        : '';
    return "This exercise's target, about " + range + from;
  }
  if (exercise && exercise.scoring_enabled === false)
    return 'This exercise is not scored, so the numbers above stand on their own.';
  return loadFailed
    ? "Your band couldn't be loaded, so this take wasn't scored against it."
    : 'You have no pitch band, so there is no time in your band.';
}

export function recapNumbers(
  ui: PracticeUI,
  state: PracticeState,
  recap: Recap,
  takeExercise: Exercise | null,
  loadFailed: boolean,
  durationS: number,
  bands: { target: L.Band | null; resonanceTarget: L.Band | null }
) {
  const summary = recap.summary;
  const resonanceBand =
    takeExercise?.metric === 'formant_dispersion_hz' ? bands.resonanceTarget : null;
  const pitchRange = pitchRangeName(takeExercise);
  const voiced = clock(state.voicedS) ?? '0:00';
  const { takeTrace, audioS } = state;
  return function render() {
    const cells = state.contrast?.cells(state.resonanceUnit) ?? [
      summary.percentInTarget != null
        ? statCell({
            label: 'Time in ' + (takeExercise ? 'the target' : 'your band'),
            value: percent(summary.percentInTarget),
            caption: 'of ' + voiced + ' voiced time',
          })
        : statCell({
            label: 'Voiced time',
            value: voiced,
            caption: 'of ' + (clock(durationS) ?? '0:00'),
          }),
    ];
    const exercise =
      takeExercise && (recap.exerciseAdherence != null || recap.exerciseReason)
        ? exerciseCell(recap, takeExercise)
        : null;
    if (exercise) cells.push(exercise.cell);
    // Live resonance has no band outside a resonance exercise; the saved analysis measures it.
    if (!resonanceBand && !state.contrast)
      cells.push(
        statCell({
          label: 'Resonance',
          metric: 'resonance',
          placeholder: true,
          value: PLACEHOLDER + ' ' + SL.resonanceUnitLabel(state.resonanceUnit),
          caption: 'Measured when you save and analyze.',
        })
      );
    ui.recapDelta.replaceChildren(
      ...recapDeltas(state, bands.target, exercise?.where ?? 'on the contour').map(delta)
    );
    const caption =
      state.contrast?.caption ??
      standingCaption(
        state,
        takeExercise,
        takeExercise?.metric === 'formant_dispersion_hz' ? resonanceBand : bands.target,
        loadFailed
      );
    ui.recapScales.replaceChildren(
      ...recapScales({
        ...summary,
        pitchBand: bands.target,
        pitchRange,
        margins: state.targets.near_margins,
        resonanceBand,
        resonanceUnit: state.resonanceUnit,
      }),
      ui.recapDelta,
      el('p', { class: 'va-caption', text: caption })
    );
    ui.summaryStats.replaceChildren(...cells);
    const pitch = state.pitchSamples;
    const s = state.sibilants;
    if (pitch.length || s) {
      const range = pitch.length
        ? 'Whole take · Pitch range (5th–95th percentile) ' +
          Math.round(L.percentile(pitch, 0.05)!) +
          '–' +
          Math.round(L.percentile(pitch, 0.95)!) +
          ' Hz. ' +
          speechDetails(L.percentile(pitch, 0.75)! - L.percentile(pitch, 0.25)!)
        : '';
      const brightness = s
        ? 'Window with the most sibilant sound (up to 2 s) · ' +
          speechDetails(null, s.center_of_gravity_hz, s.total_duration_s)
        : '';
      ui.recapAfterNumbers.append(
        el('p', { class: 'va-caption', text: [range, brightness].filter(Boolean).join(' ') })
      );
    }
    const width = ui.numbersBlock.clientWidth || 640;
    const lane = recapLane(takeTrace, bands.target, pitchRange, audioS, width);
    ui.recapLane.replaceChildren(...(lane ? [lane] : []));
  };
}
