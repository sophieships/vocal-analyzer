// The open recording's page-wide keys (web/app/studio/transport-keys.ts) with the controls that
// share its page: Space presses a focused button and plays or pauses from anywhere else.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { player } from '../../web/app/components/player';
import { undoBar } from '../../web/app/components/undo-bar';
import { seekTimeFromKey } from '../../web/app/studio/scrub-logic';
import { TranscriptRows } from '../../web/app/studio/transcript-rows';
import { bindTransportKeys } from '../../web/app/studio/transport-keys';
import { makeTimeline } from './analysis-report-fixture';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const dom = new JSDOM('<body></body>', { url: 'http://localhost/#recordings/s1' });
Object.assign(globalThis, {
  window: dom.window,
  document: dom.window.document,
  Element: dom.window.Element,
});
dom.window.matchMedia = () => ({ matches: false, addEventListener() {} });
const doc = dom.window.document as Document;

let toggles = 0;
const seeks: number[] = [];
bindTransportKeys(
  () => true,
  () => (toggles += 1),
  { currentTime: 20, duration: 60 },
  (time) => seeks.push(time)
);

/** Presses `code` on `target` as a browser does: Space clicks a button unless the page canceled its keydown. */
function press(target: HTMLElement, code = 'Space') {
  target.focus();
  const key = code === 'Space' ? ' ' : code;
  const event = new dom.window.KeyboardEvent('keydown', {
    code,
    key,
    bubbles: true,
    cancelable: true,
  });
  const allowed = target.dispatchEvent(event);
  if (allowed && code === 'Space' && target.matches('button')) target.click();
  return allowed;
}
function shown<Node extends HTMLElement>(node: Node): Node {
  toggles = 0;
  seeks.length = 0;
  doc.body.replaceChildren(node);
  return node;
}

test('Space on Undo undoes the discard and leaves the open recording as it was', () => {
  let undone = 0;
  const bar = undoBar({ onUndo: () => (undone += 1), onHold: () => {} });
  press(shown(bar.root).querySelector('button')!);
  assert.deepEqual({ undone, toggles }, { undone: 1, toggles: 0 });
});

test("Space presses the player's own buttons once each", () => {
  const pressed: string[] = [];
  const transport = player({
    clock: String,
    keyTime: seekTimeFromKey,
    onToggle: () => pressed.push('play'),
    onLoop: () => pressed.push('loop'),
    onSpeed: () => pressed.push('speed'),
    onSeek: () => {},
  });
  shown(transport.root);
  transport.setAudio(true);
  transport.setLoop(false, true);
  for (const name of ['play', 'loop', 'speed'])
    press(transport.root.querySelector<HTMLElement>('.va-player__' + name)!);
  assert.deepEqual({ pressed, toggles }, { pressed: ['play', 'loop', 'speed'], toggles: 0 });
});

test("Space on a transcript row's time plays or pauses instead of starting the phrase again", () => {
  const rows = new TranscriptRows(shown(doc.createElement('section')));
  const phrases: number[] = [];
  rows.onSeek((time) => phrases.push(time));
  rows.setData({
    transcript: {
      full_text: 'Hi',
      model_name: 'small',
      vowel_formants: [],
      segments: [{ text: 'Hi', start: 1, end: 1.4 }],
      non_speech_spans: [],
    },
    timeline: makeTimeline(),
    targets: {},
  });
  const time = doc.querySelector<HTMLElement>('.va-trow__time')!;
  press(time);
  press(time);
  assert.deepEqual({ toggles, phrases }, { toggles: 2, phrases: [] });
});

// Opening a recording leaves the focus on its row in the list, or on Back at phone width.
test('Space plays the recording just opened, from its row and from Back', () => {
  const button = (className: string, attributes: Record<string, string> = {}) => {
    const node = doc.createElement('button');
    node.className = className;
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    return node;
  };
  const allowed = (node: HTMLElement) => press(shown(node));
  assert.equal(allowed(button('va-row__main', { 'aria-current': 'true' })), false);
  assert.equal(toggles, 1);
  assert.equal(allowed(button('va-btn va-header__back')), false);
  assert.equal(toggles, 1);
  // Another row opens its recording, and in Select mode the open row is a checkbox.
  assert.equal(allowed(button('va-row__main')), true);
  assert.equal(allowed(button('va-row__main', { 'aria-current': 'true', role: 'checkbox' })), true);
  assert.equal(toggles, 0);
});

test('Space plays or pauses from the page, a link and the scrub, which it does not press', () => {
  const link = shown(doc.createElement('a'));
  link.href = '#practice';
  const scrub = doc.createElement('div');
  scrub.setAttribute('role', 'slider');
  scrub.tabIndex = 0;
  doc.body.append(scrub);
  for (const target of [doc.body, link, scrub]) assert.equal(press(target), false);
  assert.equal(toggles, 3);
});

test('the arrow keys seek with a button focused, and form fields keep every key', () => {
  const button = shown(doc.createElement('button'));
  press(button, 'ArrowLeft');
  press(button, 'ArrowRight');
  assert.deepEqual(seeks, [15, 25]);
  const field = shown(doc.createElement('input'));
  assert.equal(press(field) && press(field, 'ArrowLeft'), true);
  assert.deepEqual({ toggles, seeks }, { toggles: 0, seeks: [] });
});
