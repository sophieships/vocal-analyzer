import type { SegmentView } from '../application/generated';
import { button } from '../components/button';
import { setControlLocked } from '../shared/control-lock';
import { el, setText } from '../shared/dom-helpers';
import { prefs } from '../prefs';
import { selectedExercise } from './reading-passage';
import { registerPracticeModule, type PracticeHost } from './registry';
import { takeBusy, takeKind } from './take-machine';
import type { PracticeState } from './types';

let host: PracticeHost;
let state: PracticeState;
let displayedStair: SegmentView | undefined;

const previous = button({
  label: 'Previous',
  kind: 'secondary',
  dense: true,
  onPress: () => host.moveSegment('previous'),
});
const next = button({
  label: 'Next',
  kind: 'secondary',
  dense: true,
  onPress: () => host.moveSegment('next'),
});
const heading = el('h3', { attrs: { id: 'practice-reading-heading' } });
const counter = el('p', { class: 'va-caption' });
const line = el('p', {
  class: 'va-reading-passage__line',
  attrs: { 'aria-live': 'polite', 'aria-atomic': 'true' },
});
const passage = el('section', {
  class: 'va-reading-passage',
  attrs: { 'aria-labelledby': 'practice-reading-heading', hidden: '' },
  children: [
    heading,
    counter,
    line,
    el('div', { class: 'va-reading-passage__controls', children: [previous, next] }),
  ],
});
const stair = el('ol', {
  class: 'va-stair-syllables',
  attrs: { role: 'list', 'aria-label': 'Pitch stair steps', 'aria-live': 'polite', hidden: '' },
});

function render() {
  const exercise = state.take
    ? state.takeDefinition
    : selectedExercise(state, prefs.get()?.reading_passage);
  const sequence = exercise?.sequences?.[0];
  const index = sequence ? (state.segmentCursors.get(sequence.id) ?? 0) : 0;
  const segment = sequence?.segments[index];
  const reading = exercise?.kind === 'phrase_read' && segment?.text;
  if (passage.hidden === Boolean(reading)) passage.hidden = !reading;
  if (reading && sequence) {
    const locked = takeBusy(state) && takeKind(state) !== 'running';
    setControlLocked(previous, locked);
    setControlLocked(next, locked);
    setText(heading, sequence.title);
    setText(counter, `Line ${index + 1} of ${sequence.segments.length}`);
    setText(line, reading);
  }

  const stairSegment =
    exercise?.kind === 'pitch_stair' && segment?.syllables?.length ? segment : undefined;
  if (stairSegment === displayedStair) return;
  displayedStair = stairSegment;
  stair.hidden = !stairSegment;
  if (!stairSegment) return;
  const points = exercise!.syllable_points!;
  const low = Math.min(...points.map((point) => point.value));
  const high = Math.max(...points.map((point) => point.value));
  stair.replaceChildren(
    ...stairSegment.syllables!.map((syllable, step) => {
      const value = points[step].value;
      const level = value === low ? 'low' : value === high ? 'high' : 'mid';
      return el('li', {
        attrs: { 'data-level': level },
        style: `grid-column: ${step + 1}`,
        children: [
          el('span', { class: 'va-stair-syllables__label', text: syllable }),
          el('span', { class: 'va-visually-hidden', text: ` (${level})` }),
        ],
      });
    })
  );
}

registerPracticeModule({
  id: 'exercise-text',
  feature: 'Phrase lines',
  build(slots, practiceState, practiceHost) {
    state = practiceState;
    host = practiceHost;
    slots.gaugeZone.before(passage);
    slots.gaugeZone.querySelector('.va-contour-strip__plot')!.before(stair);
  },
  onExerciseChange: render,
  onActivate: render,
  onSegmentChange: render,
  onRenderLive: render,
  onReset: render,
  onTransportSync: render,
  hidesSequenceControls: () => !passage.hidden || !stair.hidden,
  savePayload(ctx) {
    if (state.takeDefinition?.kind !== 'phrase_read' || !ctx?.supplied.text_ids) return {};
    const sequence = state.takeDefinition.sequences?.find(
      (row) => row.id === ctx.supplied.sequence_id
    );
    const text = [...new Set(ctx.supplied.text_ids)]
      .map((id) => sequence?.segments.find((segment) => segment.id === id)?.text)
      .filter(Boolean)
      .join('\n');
    return text ? { phrase_text: text } : {};
  },
});
