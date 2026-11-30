// The theme store (web/app/theme.ts) that the header toggle and Settings' Appearance share, and
// theme-init.ts, which follows the device while no theme is saved (Appearance "System").
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test, { before } from 'node:test';
import type { theme as Theme } from '../../web/app/theme';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const dom = new JSDOM(
  '<html><head><meta name="theme-color" content="#141319"></head><body></body></html>',
  { url: 'http://localhost/' }
);
let deviceLight = false;
const deviceListeners: Array<() => void> = [];
dom.window.matchMedia = () => ({
  get matches() {
    return deviceLight;
  },
  addEventListener: (_type: string, listener: () => void) => {
    deviceListeners.push(listener);
  },
});
Object.assign(globalThis, {
  window: dom.window,
  document: dom.window.document,
  localStorage: dom.window.localStorage,
  CustomEvent: dom.window.CustomEvent,
});
const html = dom.window.document.documentElement;

// Imported once the page and the device stub exist, because theme-init applies the theme on import.
let theme: typeof Theme;
before(async () => {
  ({ theme } = await import('../../web/app/theme'));
  await import('../../web/app/theme-init');
});

function deviceTurns(light: boolean) {
  deviceLight = light;
  deviceListeners.forEach((listener) => listener());
}

test('with no saved theme the page follows the device as it changes', () => {
  assert.equal(theme.appearance(), 'system');
  assert.equal(html.getAttribute('data-theme'), 'dark');
  deviceTurns(true);
  assert.equal(html.getAttribute('data-theme'), 'light');
  deviceTurns(false);
});

test('a chosen theme is saved and stays when the device changes', () => {
  theme.setAppearance('light');
  assert.equal(localStorage.getItem('va-theme'), 'light');
  assert.equal(theme.appearance(), 'light');
  deviceTurns(false);
  assert.equal(html.getAttribute('data-theme'), 'light');
});

function pressToggleTwice() {
  const seen: Array<{ appearance: string; stored: string | null; shown: string | null }> = [];
  const listener = () =>
    seen.push({
      appearance: theme.appearance(),
      stored: localStorage.getItem('va-theme'),
      shown: html.getAttribute('data-theme'),
    });
  dom.window.addEventListener('va-theme-change', listener);
  theme.toggle();
  theme.toggle();
  dom.window.removeEventListener('va-theme-change', listener);
  return seen;
}

test('on a dark device the toggle saves Light from System, and the second press follows the device again', () => {
  theme.setAppearance('system');
  assert.deepEqual(pressToggleTwice(), [
    { appearance: 'light', stored: 'light', shown: 'light' },
    { appearance: 'system', stored: null, shown: 'dark' },
  ]);
});

test('on a light device the toggle saves Dark from System, and the second press follows the device again', () => {
  deviceTurns(true);
  theme.setAppearance('system');
  assert.deepEqual(pressToggleTwice(), [
    { appearance: 'dark', stored: 'dark', shown: 'dark' },
    { appearance: 'system', stored: null, shown: 'light' },
  ]);
  deviceTurns(false);
});

test('from a saved theme that matches the device, the toggle saves the other one', () => {
  theme.setAppearance('dark');
  theme.toggle();
  assert.equal(localStorage.getItem('va-theme'), 'light');
  assert.equal(theme.appearance(), 'light');
});

test("System forgets the saved theme and shows the device's", () => {
  theme.setAppearance('dark');
  deviceLight = true;
  theme.setAppearance('system');
  assert.equal(localStorage.getItem('va-theme'), null);
  assert.equal(html.getAttribute('data-theme'), 'light');
  deviceLight = false;
});

// The browser's own bar takes the page's background, --surface-0, in the theme shown.
test("the browser bar color follows the theme shown, saved or the device's", () => {
  const bar = () => document.querySelector('meta[name="theme-color"]')!.getAttribute('content');
  theme.setAppearance('light');
  assert.equal(bar(), '#f2f1f6');
  theme.setAppearance('dark');
  assert.equal(bar(), '#141319');
  theme.setAppearance('system');
  deviceTurns(true);
  assert.equal(bar(), '#f2f1f6');
  deviceTurns(false);
  assert.equal(bar(), '#141319');
});
