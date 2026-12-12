/*
 * Vowel chains on Resonance target: pick a vowel, one of its chains and a step, then say the step's
 * text. The selection names the sequence and its cursor; Start freezes the position into the take
 * context (take-context.ts). While a take or its recap lives, the panel shows that frozen position
 * and its controls are locked. The step's text sits just above the live gauges in both layouts, so a
 * phone shows it with the gauge; the setup controls stay in the aside.
 */
import type { SegmentSequenceView } from '../application/generated';
import { button } from '../components/button';
import { segmented } from '../components/segmented';
import { select } from '../components/select';
import { prefs as P } from '../prefs';
import { setControlLocked } from '../shared/control-lock';
import { el, setAttr, setText } from '../shared/dom-helpers';
import { chainSequences, currentChain, isChainId } from './chain-position';
import { registerPracticeModule, type PracticeHost } from './registry';
import type { Exercise, Gauge, PracticeState } from './types';
import { takeBusy, takeKind } from './take-machine';

let state: PracticeState;
let host: PracticeHost;
let hostSequenceControls: HTMLElement | null = null;
// The chain chosen last, kept while another exercise is picked so coming back finds it again.
let chosen: string | undefined;
let vowelsFor = '';
let chainsFor = '';
let chainButtons: HTMLButtonElement[] = [];

const vowel = select({
  label: 'Vowel',
  options: [],
  value: '',
  onChange(next) {
    if (next !== currentChain(state)?.vowel) choose(next, 1);
    render();
  },
});
const chains = el('div', { class: 'va-vowel-chains__chains' });
const less = button({
  label: 'Less complex',
  kind: 'secondary',
  dense: true,
  onPress: () => move(-1),
});
const more = button({
  label: 'More complex',
  kind: 'secondary',
  dense: true,
  onPress: () => move(1),
});
const note = el('p', { class: 'va-caption' });
const instruction = el('p', { class: 'va-caption' });
const compare = el('p', { class: 'va-caption' });
const setup = el('section', {
  class: 'va-vowel-chains',
  attrs: { hidden: '', 'aria-labelledby': 'vowel-chains-heading' },
  children: [
    el('h3', {
      class: 'va-vowel-chains__title',
      text: 'Vowel chains',
      attrs: { id: 'vowel-chains-heading' },
    }),
    vowel.root,
    note,
    chains,
    el('div', { class: 'va-vowel-chains__steps', children: [less, more] }),
    instruction,
    compare,
  ],
});
const counter = el('p', { class: 'va-chain-prompt__counter' });
// The one live region for the step's text: the node moves with the layout and is never copied.
const text = el('p', { class: 'va-chain-prompt__text', attrs: { 'aria-live': 'polite' } });
// A phone pushes the gauge below a long step at large text sizes, so the step's row repeats the
// resonance gauge's value. The gauge keeps the announcement; the row's copy is hidden from it.
const liveValue = el('p', { class: 'va-chain-prompt__live', attrs: { 'aria-hidden': 'true' } });
let resonance: Gauge | null = null;
const prompt = el('div', {
  class: 'va-chain-prompt',
  attrs: { hidden: '', 'data-block': 'chain_prompt' },
  children: [el('div', { class: 'va-chain-prompt__head', children: [counter, liveValue] }), text],
});

function renderLive() {
  const value =
    resonance && takeKind(state) === 'running' ? (state.live?.dispView.value ?? null) : null;
  const off = !resonance || !state.gaugeFields.includes('formant_dispersion');
  if (liveValue.hidden !== off) liveValue.hidden = off; // runs on every live repaint
  if (resonance)
    setText(
      liveValue,
      'resonance ' +
        (value === null ? '—' : resonance.format.numeral(value)) +
        ' ' +
        resonance.format.unit()
    );
}

function shown(): Exercise | null {
  return state.take ? state.takeDefinition : (state.exercisesById[state.exercise] ?? null);
}

const locked = () => takeBusy(state) || !!state.take;
const chainId = (vowel: string, index: number) => `chain-${vowel}-${index}`;
const vowelOf = (sequence: SegmentSequenceView) => sequence.id.split('-')[1];

function choose(vowel: string, index: number) {
  const sequence = chainSequences(state.exercisesById[state.exercise]).find(
    (item) => item.id === chainId(vowel, index)
  );
  if (locked() || !sequence || sequence.id === state.sequenceId) return;
  state.sequenceId = chosen = sequence.id;
  state.segmentCursors.set(sequence.id, 0);
  changed();
}

function move(by: number) {
  const position = currentChain(state);
  const sequence =
    position &&
    chainSequences(shown()).find(
      (item) => item.id === chainId(position.vowel, position.chainIndex)
    );
  const next = position ? position.step - 1 + by : -1;
  if (locked() || !sequence || next < 0 || next >= sequence.segments.length) return;
  state.segmentCursors.set(sequence.id, next);
  changed();
}

function changed() {
  render();
  host.syncTransport();
}

function rebuild(list: SegmentSequenceView[], current: string) {
  const ids = list.map((item) => item.id).join();
  if (ids !== vowelsFor) {
    vowelsFor = ids;
    vowel.control.replaceChildren(
      ...list
        .filter((item) => item.id.endsWith('-1'))
        .map((item) => {
          const word = /^as in (\w+)/.exec(item.description ?? '')?.[1];
          return el('option', {
            text: item.title + (word ? ', as in ' + word : ''),
            attrs: { value: vowelOf(item) },
          });
        })
    );
  }
  if (ids + current === chainsFor) return;
  chainsFor = ids + current;
  const options = list
    .filter((item) => vowelOf(item) === current)
    .map((_item, at) => ({ value: String(at + 1), label: 'Chain ' + (at + 1) }));
  // One chain needs no choice; two to four are a Segmented control.
  const control =
    options.length < 2
      ? null
      : segmented({
          label: 'Chain',
          options,
          value: '1',
          onChange: (index) => choose(current, Number(index)),
        });
  chainButtons = control ? [...control.querySelectorAll<HTMLButtonElement>('.va-seg__btn')] : [];
  chains.replaceChildren(...(control ? [control] : []));
}

function render() {
  const list = chainSequences(shown());
  const position = list.length ? currentChain(state) : null;
  const sequence =
    position && list.find((item) => item.id === chainId(position.vowel, position.chainIndex));
  setup.hidden = prompt.hidden = !sequence;
  renderLive();
  if (!position || !sequence) return;
  const off = locked();
  rebuild(list, position.vowel);
  if (vowel.control.value !== position.vowel) vowel.control.value = position.vowel;
  vowel.control.disabled = off;
  chainButtons.forEach((node, at) => {
    setAttr(node, 'aria-pressed', String(at + 1 === position.chainIndex));
    node.disabled = off;
  });
  chains.hidden = !chainButtons.length;
  setControlLocked(less, off || position.step <= 1);
  setControlLocked(more, off || position.step >= sequence.segments.length);
  const segment = sequence.segments[position.step - 1];
  const words = [
    sequence.title +
      ', chain ' +
      position.chainIndex +
      ', step ' +
      position.step +
      ' of ' +
      sequence.segments.length,
    segment.text ?? '',
    sequence.title + ' ' + (sequence.description ?? ''),
    segment.instruction ?? '',
    'Compare readings on “' +
      (sequence.segments[0].text ?? '') +
      '”: the sounds around it move the reading.',
  ];
  [counter, text, note, instruction, compare].forEach((node, at) => setText(node, words[at]));
}

registerPracticeModule({
  id: 'vowel-chains',
  feature: 'Vowel chains',
  build(slots, practiceState, practiceHost) {
    state = practiceState;
    host = practiceHost;
    // The display unit can change in Settings while the page is open.
    P.subscribe(() => renderLive());
    const aside = slots.asideFooter.parentElement;
    (aside?.querySelector(':scope > .rule') ?? slots.asideFooter).before(setup);
    hostSequenceControls = slots.transportRow.querySelector('[aria-label="Sequence controls"]');
  },
  // After the host places its gauge controls, so the step sits right above the gauges.
  onLayout(_mode, slots) {
    slots.gaugeZone.before(prompt);
  },
  onGaugeBuilt(gauge, def) {
    if (def.key === 'formant_dispersion') resonance = gauge;
    renderLive();
  },
  onRenderLive: renderLive,
  onExerciseChange(def) {
    const list = chainSequences(def);
    if (!state.take && list.length && !list.some((item) => item.id === state.sequenceId))
      state.sequenceId = list.find((item) => item.id === chosen)?.id ?? list[0].id;
    else if (!state.take && !list.length && isChainId(state.sequenceId))
      state.sequenceId = undefined;
    render();
  },
  // The chain's own controls choose the step, so the host's Previous and Next stay away from a chain take.
  onTakeStart(ctx) {
    if (ctx?.supplied.chain_vowel) hostSequenceControls?.setAttribute('hidden', '');
    render();
  },
  onTransportSync: render,
  onReset: render,
});
