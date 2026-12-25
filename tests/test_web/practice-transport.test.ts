// The Transport (web/app/components/transport.ts) and Practice's take keys
// (web/app/practice/practice-controls.ts): what the transport shows from Start to Stop, and which
// keys start and stop a take.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { transport } from '../../web/app/components/transport';
import { takeKeys } from '../../web/app/practice/practice-controls';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const dom = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, {
  window: dom.window,
  document: dom.window.document,
  Element: dom.window.Element,
});
const doc = dom.window.document as Document;

const clock = (s: number) => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
const shown = (root: HTMLElement, name: string) => {
  const node = root.querySelector('.va-transport__' + name) as HTMLElement;
  return node.hidden ? null : node.textContent;
};
const parts = (root: HTMLElement) => ({
  title: shown(root, 'title'),
  caption: root.querySelector('.va-transport__caption')!.textContent,
  time: shown(root, 'time'),
  band: shown(root, 'band'),
  label: root.querySelector('.va-transport__label')!.textContent,
  word: shown(root, 'word'),
  level: (root.querySelector('.va-transport__level') as HTMLElement).hidden
    ? null
    : (root.querySelector('.va-transport__fill') as HTMLElement).style.width,
});
const make = (onPress: (event: MouseEvent) => void = () => {}) => {
  const settings = doc.createElement('button');
  settings.textContent = 'Settings';
  return transport({ clock, onPress, settings });
};

test('the transport reads its state until the voice starts, then counts from it with the time in the band', () => {
  const presses: number[] = [];
  const t = make((event) => presses.push(event.detail));
  doc.body.append(t.root);
  t.setLead('Ready', 'Press Start or Space.');
  assert.deepEqual(parts(t.root), {
    title: 'Ready',
    caption: 'Press Start or Space.',
    time: null,
    band: null,
    label: 'Start',
    word: null,
    level: null,
  });
  t.setRunning(true);
  t.setLead('Ready when you are', 'The clock starts when you speak.');
  t.setRight({ device: null, word: 'Listening' });
  t.render({ elapsedS: null, inBandS: null, range: 'your band', level: 0.3 });
  assert.deepEqual(parts(t.root), {
    title: 'Ready when you are',
    caption: 'The clock starts when you speak.',
    time: null,
    band: null,
    label: 'Stop',
    word: 'Listening',
    level: '30%',
  });
  t.render({ elapsedS: 75.4, inBandS: 42, range: 'your band', level: 0.55 });
  assert.deepEqual(parts(t.root), {
    title: null,
    caption: '',
    time: '1:15',
    band: '0:42 inside your band',
    label: 'Stop',
    word: 'Listening',
    level: '55%',
  });
  t.render({ elapsedS: 76, inBandS: 42, range: 'the target', level: 0.55 });
  assert.equal(parts(t.root).band, '0:42 inside the target');
  t.setCaption('Finishing…');
  assert.deepEqual([parts(t.root).time, parts(t.root).caption], ['1:16', 'Finishing…']);
  t.button.click();
  assert.deepEqual(presses, [0]);
  t.setRunning(false);
  t.setLead('Ready', 'Press Start or Space.');
  assert.deepEqual(
    [parts(t.root).title, parts(t.root).time, parts(t.root).label],
    ['Ready', null, 'Start']
  );
});

test('a message written into the caption stays while the state repeats, and goes when it changes', () => {
  const t = make();
  t.setLead('Ready', 'Press Start or Space.');
  t.caption.textContent = "Couldn't save the feedback mode.";
  t.setLead('Ready', 'Press Start or Space.');
  assert.equal(t.caption.textContent, "Couldn't save the feedback mode.");
  t.setLead('Starting', 'Requesting microphone…');
  assert.equal(t.caption.textContent, 'Requesting microphone…');
});

test('without a time in the band (Glance, Blind or no band) the transport shows only the clock', () => {
  const t = make();
  t.setRunning(true);
  t.render({ elapsedS: 12, inBandS: 8, range: 'the target', level: 0.2 });
  t.render({ elapsedS: 13, inBandS: null, range: 'the target', level: 1.4 });
  assert.deepEqual(
    [parts(t.root).time, parts(t.root).band, parts(t.root).level],
    ['0:13', null, '100%']
  );
});

test('Space starts and Esc stops a take, except on a focused control or inside a dialog', () => {
  const calls: string[] = [];
  let active = true;
  takeKeys({
    active: () => active,
    taking: () => false,
    start: () => calls.push('start'),
    stop: () => calls.push('stop'),
    peek: (on) => calls.push(on ? 'peek' : 'unpeek'),
  });
  const press = (target: Element, key: string, repeat = false) => {
    const event = new dom.window.KeyboardEvent('keydown', {
      key,
      repeat,
      bubbles: true,
      cancelable: true,
    });
    target.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const page = doc.createElement('div');
  const control = doc.createElement('button');
  const dialog = doc.createElement('dialog');
  const inDialog = doc.createElement('p');
  dialog.append(inDialog);
  doc.body.append(page, control, dialog);
  assert.equal(press(page, ' '), true, 'Space on the page is taken for Start, not scrolling');
  page.dispatchEvent(new dom.window.KeyboardEvent('keyup', { key: ' ', bubbles: true }));
  press(page, 'Escape');
  assert.deepEqual(calls, ['start', 'unpeek', 'stop']);
  calls.length = 0;
  assert.equal(press(control, ' '), false, 'Space keeps pressing the focused button');
  press(page, ' ', true);
  dialog.open = true;
  press(inDialog, 'Escape');
  press(inDialog, ' ');
  press(page, 'Escape');
  dialog.open = false;
  active = false;
  press(page, ' ');
  press(page, 'Escape');
  assert.deepEqual(calls, []);
});

test('while a take runs, Space held is the peek key and never starts or stops the take', () => {
  const calls: string[] = [];
  document.body.replaceChildren();
  const page = doc.createElement('div');
  const stop = doc.createElement('button');
  const peekButton = doc.createElement('button');
  peekButton.className = 'va-practice__peek';
  const circle = doc.createElement('button');
  circle.className = 'va-transport__circle';
  doc.body.append(page, stop, peekButton, circle);
  takeKeys({
    active: () => true,
    taking: () => true,
    start: () => calls.push('start'),
    stop: () => calls.push('stop'),
    peek: (on) => calls.push(on ? 'peek' : 'unpeek'),
  });
  const key = (target: Element, type: string, key: string, repeat = false) => {
    const event = new dom.window.KeyboardEvent(type, {
      key,
      repeat,
      bubbles: true,
      cancelable: true,
    });
    target.dispatchEvent(event);
    return event.defaultPrevented;
  };
  assert.equal(key(page, 'keydown', ' '), true, 'Space on the page peeks instead of scrolling');
  key(page, 'keydown', ' ', true);
  key(page, 'keyup', ' ');
  assert.equal(key(peekButton, 'keydown', ' '), true, 'Space on the peek button peeks');
  key(peekButton, 'keyup', ' ');
  assert.deepEqual(calls, ['peek', 'peek', 'unpeek', 'peek', 'unpeek']);
  calls.length = 0;
  assert.equal(key(circle, 'keydown', ' '), true, 'Space on the focused circle peeks');
  assert.equal(
    key(circle, 'keyup', ' '),
    true,
    'releasing Space on the circle does not press Stop'
  );
  assert.deepEqual(calls, ['peek', 'unpeek']);
  calls.length = 0;
  assert.equal(key(stop, 'keydown', ' '), false, 'Space keeps pressing another focused button');
  key(page, 'keydown', 'Escape');
  assert.deepEqual(calls, ['stop']);
});
