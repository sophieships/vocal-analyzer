// The Transport (web/app/components/transport.ts) and Practice's take keys
// (web/app/practice/practice-controls.ts): what the transport shows from Start to Stop, and which
// keys start and stop a take.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { transport } from '../../web/app/components/transport';
import { takeKeys } from '../../web/app/practice/practice-controls';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
const dom = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, Element: dom.window.Element });
const doc = dom.window.document as Document;

const clock = (s: number) => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
const parts = (root: HTMLElement) => ({
  time: root.querySelector('.va-transport__time')!.textContent,
  band: (root.querySelector('.va-transport__band') as HTMLElement).hidden ? null : root.querySelector('.va-transport__band')!.textContent,
  label: root.querySelector('.va-transport__label')!.textContent,
  level: (root.querySelector('.va-transport__fill') as HTMLElement).style.width,
  running: root.hasAttribute('data-running'),
});

test('the transport reads Start, then counts from 0:00 with the level and Recording while it runs', () => {
  const presses: number[] = [];
  const t = transport({ clock, onPress: event => presses.push(event.detail) });
  doc.body.append(t.root);
  assert.deepEqual(parts(t.root), { time: '', band: null, label: 'Start', level: '', running: false });
  t.setRunning(true);
  assert.deepEqual(parts(t.root), { time: '0:00', band: null, label: 'Stop', level: '', running: true });
  assert.match(t.root.textContent!, /Recording/);
  t.render({ elapsedS: 75.4, inBandS: 42, level: 0.55 });
  assert.deepEqual(parts(t.root), { time: '1:15', band: '0:42 inside your band', label: 'Stop', level: '55%', running: true });
  t.button.click();
  assert.deepEqual(presses, [0]);
  t.setRunning(false);
  assert.deepEqual(parts(t.root), { time: '', band: null, label: 'Start', level: '0%', running: false });
});

test('without a time in the band (Glance, Blind or no band) the transport shows only the clock', () => {
  const t = transport({ clock, onPress: () => {} });
  t.setRunning(true);
  t.render({ elapsedS: 12, inBandS: 8, level: 0.2 });
  t.render({ elapsedS: 13, inBandS: null, level: 1.4 });
  assert.deepEqual(parts(t.root), { time: '0:13', band: null, label: 'Stop', level: '100%', running: true });
});

test('Space starts and Esc stops a take, except on a focused control or inside a dialog', () => {
  const calls: string[] = [];
  let active = true;
  takeKeys({ active: () => active, taking: () => false, start: () => calls.push('start'), stop: () => calls.push('stop'),
    peek: on => calls.push(on ? 'peek' : 'unpeek') });
  const press = (target: Element, key: string, repeat = false) => {
    const event = new dom.window.KeyboardEvent('keydown', { key, repeat, bubbles: true, cancelable: true });
    target.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const page = doc.createElement('div');
  const control = doc.createElement('button');
  const dialog = doc.createElement('div');
  dialog.setAttribute('role', 'dialog');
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
  press(inDialog, 'Escape');
  press(inDialog, ' ');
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
  doc.body.append(page, stop, peekButton);
  takeKeys({ active: () => true, taking: () => true, start: () => calls.push('start'), stop: () => calls.push('stop'),
    peek: on => calls.push(on ? 'peek' : 'unpeek') });
  const key = (target: Element, type: string, key: string, repeat = false) => {
    const event = new dom.window.KeyboardEvent(type, { key, repeat, bubbles: true, cancelable: true });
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
  assert.equal(key(stop, 'keydown', ' '), false, 'Space keeps pressing another focused button');
  key(page, 'keydown', 'Escape');
  assert.deepEqual(calls, ['stop']);
});
