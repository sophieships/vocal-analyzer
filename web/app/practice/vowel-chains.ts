/*
 * Vowel chains on Resonance Target: pick a vowel, one of its chains and a step, then say the step's
 * text. The selection names the sequence and its cursor; Start freezes the position into the take
 * context (take-context.ts). While a take or its recap lives, the panel shows that frozen position
 * and its controls are locked. The step's text sits just above the live gauges in both layouts, so a
 * phone shows it with the ring; the setup controls stay in the aside.
 */
import type { SegmentSequenceView } from '../application/generated';
import { prefs as P } from '../prefs';
import { el, setAttr, setText } from '../shared/dom-helpers';
import { chainSequences, currentChain, isChainId } from './chain-position';
import { registerPracticeModule, type PracticeHost } from './registry';
import type { Exercise, Gauge, PracticeState } from './types';

let state: PracticeState;
let host: PracticeHost;
let hostSequenceControls: HTMLElement | null = null;
// The chain chosen last, kept while another exercise is picked so coming back finds it again.
let chosen: string | undefined;
let vowelsFor = '';
let chainsFor = '';
const vowelButtons = new Map<string, HTMLButtonElement>();
const chainButtons: HTMLButtonElement[] = [];

const button = (text: string, onClick: () => void, attrs: Record<string, string> = {}) => el('button', {
  class: 'disabled:opacity-50 disabled:cursor-not-allowed', text, attrs: { type: 'button', ...attrs }, on: { click: onClick } });
const vowels = el('div', { class: 'seg mt-2 grid grid-cols-3', attrs: { role: 'group', 'aria-label': 'Chain vowel' } });
const chains = el('div', { class: 'seg', attrs: { role: 'group', 'aria-label': 'Chain' } });
const less = button('Less complex', () => move(-1));
const more = button('More complex', () => move(1));
less.className = more.className = 'btn-ghost rounded-lg px-3 h-8 text-xs disabled:opacity-50 disabled:cursor-not-allowed';
const note = el('p', { class: 'text-xs text-fog2 mt-2 leading-relaxed' });
const instruction = el('p', { class: 'text-xs text-fog2 mt-3 leading-relaxed' });
const targetWord = el('p', { class: 'text-xs text-fog2 mt-1.5 leading-relaxed' });
const setup = el('section', { class: 'vowel-chains rule mt-5 pt-5', attrs: { hidden: '', 'aria-labelledby': 'vowel-chains-heading' }, children: [
  el('h3', { class: 'set-label', text: 'Vowel chains', attrs: { id: 'vowel-chains-heading' } }),
  vowels, note,
  el('div', { class: 'flex items-center gap-3 mt-3', children: [el('span', { class: 'text-xs text-fog2', text: 'Chain' }), chains] }),
  el('div', { class: 'flex flex-wrap gap-2 mt-3', children: [less, more] }),
  instruction, targetWord,
] });
const counter = el('p', { class: 'text-xs text-fog2' });
// The one live region for the step's text: the node moves with the layout and is never copied.
const text = el('p', { class: 'chain-prompt-text font-600 leading-snug mt-1', attrs: { 'aria-live': 'polite' } });
// A phone pushes the ring below a long step at large text sizes, so the step's row repeats the
// resonance gauge's value. The gauge keeps the announcement; the row's copy is hidden from it.
const liveValue = el('p', { class: 'chain-live mono text-xs', attrs: { 'aria-hidden': 'true' } });
let resonance: Gauge | null = null;
const prompt = el('div', { class: 'chain-prompt w-full', attrs: { hidden: '', 'data-block': 'chain_prompt' }, children: [
  el('div', { class: 'flex flex-wrap items-baseline justify-center gap-x-3', children: [counter, liveValue] }), text] });

function renderLive() {
  const value = resonance && state.running && !state.finishing ? state.live?.dispView.value ?? null : null;
  const off = !resonance || !state.gaugeFields.includes('formant_dispersion');
  if (liveValue.hidden !== off) liveValue.hidden = off; // runs on every live repaint
  if (resonance) setText(liveValue, 'resonance ' + (value === null ? '—' : resonance.format.numeral(value)) + ' ' + resonance.format.unit());
}

function shown(): Exercise | null {
  return state.take ? state.takeDefinition : state.exercisesById[state.exercise] ?? null;
}

const locked = () => state.running || state.starting || state.finishing || !!state.take;
const chainId = (vowel: string, index: number) => `chain-${vowel}-${index}`;
const vowelOf = (sequence: SegmentSequenceView) => sequence.id.split('-')[1];

function select(vowel: string, index: number) {
  const sequence = chainSequences(state.exercisesById[state.exercise]).find(item => item.id === chainId(vowel, index));
  if (locked() || !sequence || sequence.id === state.sequenceId) return;
  state.sequenceId = chosen = sequence.id;
  state.segmentCursors.set(sequence.id, 0);
  changed();
}

function move(by: number) {
  const position = currentChain(state);
  const sequence = position && chainSequences(shown()).find(item => item.id === chainId(position.vowel, position.chainIndex));
  const next = position ? position.step - 1 + by : -1;
  if (locked() || !sequence || next < 0 || next >= sequence.segments.length) return;
  state.segmentCursors.set(sequence.id, next);
  changed();
}

function changed() {
  render();
  host.syncTransport();
}

function pressed(node: HTMLButtonElement, on: boolean, off: boolean) {
  node.classList.toggle('on', on);
  setAttr(node, 'aria-pressed', String(on));
  node.disabled = off;
}

function rebuild(list: SegmentSequenceView[], vowel: string) {
  const ids = list.map(item => item.id).join();
  if (ids !== vowelsFor) {
    vowelsFor = ids;
    vowelButtons.clear();
    vowels.replaceChildren(...list.filter(item => item.id.endsWith('-1')).map(item => {
      const word = /^as in (\w+)/.exec(item.description ?? '')?.[1] ?? '';
      const node = button('', () => { if (vowelOf(item) !== currentChain(state)?.vowel) select(vowelOf(item), 1); });
      node.append(el('span', { text: item.title }), el('span', { class: 'text-fog2 font-normal', text: word && ' ' + word }));
      vowelButtons.set(vowelOf(item), node);
      return node;
    }));
  }
  if (ids + vowel === chainsFor) return;
  chainsFor = ids + vowel;
  chainButtons.length = 0;
  chains.replaceChildren(...list.filter(item => vowelOf(item) === vowel).map((item, at) => {
    const node = button(String(at + 1), () => select(vowel, at + 1), { 'aria-label': 'Chain ' + (at + 1) });
    chainButtons.push(node);
    return node;
  }));
}

function render() {
  const list = chainSequences(shown());
  const position = list.length ? currentChain(state) : null;
  const sequence = position && list.find(item => item.id === chainId(position.vowel, position.chainIndex));
  setup.hidden = prompt.hidden = !sequence;
  renderLive();
  if (!position || !sequence) return;
  const off = locked();
  rebuild(list, position.vowel);
  vowelButtons.forEach((node, vowel) => pressed(node, vowel === position.vowel, off));
  chainButtons.forEach((node, at) => pressed(node, at + 1 === position.chainIndex, off));
  chains.parentElement!.hidden = chainButtons.length < 2;
  less.disabled = off || position.step <= 1;
  more.disabled = off || position.step >= sequence.segments.length;
  const segment = sequence.segments[position.step - 1];
  const words = [sequence.title + ' · chain ' + position.chainIndex + ' · step ' + position.step + ' of ' + sequence.segments.length,
    segment.text ?? '', sequence.title + ' ' + (sequence.description ?? ''), segment.instruction ?? '',
    'Compare readings on “' + (sequence.segments[0].text ?? '') + '”: the sounds around it move the reading.'];
  [counter, text, note, instruction, targetWord].forEach((node, at) => setText(node, words[at]));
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
  onLayout(_mode, slots) { slots.gaugeZone.before(prompt); },
  onGaugeBuilt(gauge, def) {
    if (def.key === 'formant_dispersion') resonance = gauge;
    renderLive();
  },
  onRenderLive: renderLive,
  onExerciseChange(def) {
    const list = chainSequences(def);
    if (!state.take && list.length && !list.some(item => item.id === state.sequenceId))
      state.sequenceId = list.find(item => item.id === chosen)?.id ?? list[0].id;
    else if (!state.take && !list.length && isChainId(state.sequenceId)) state.sequenceId = undefined;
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
