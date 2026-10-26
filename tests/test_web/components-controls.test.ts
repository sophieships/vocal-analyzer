// Render tests for the Button, Chip and Explain control in web/app/components/: roles, names
// and what each does when pressed.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { button } from '../../web/app/components/button';
import { chip } from '../../web/app/components/chip';
import { explainControl } from '../../web/app/components/explain-control';

// The components touch the document only when called, so the page can come after the imports.
const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
const dom = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, { window: dom.window, document: dom.window.document });
const doc = dom.window.document as Document;


function mount<T extends Element>(node: T): T {
  doc.body.replaceChildren(node);
  return node;
}

// The accessible name the way a screen reader resolves it for these controls.
function nameOf(node: Element): string {
  const label = node.getAttribute('aria-label');
  if (label) return label;
  const by = node.getAttribute('aria-labelledby');
  if (by) return by.split(' ').map(id => doc.getElementById(id)!.textContent).join(' ');
  const forLabel = node.id && doc.querySelector(`label[for="${node.id}"]`);
  return forLabel ? forLabel.textContent! : node.textContent!;
}

test('a button runs its action on press, and a disabled one does not', () => {
  const pressed: string[] = [];
  const save = mount(button({ label: 'Delete recording', kind: 'secondary', onPress: () => pressed.push('delete') }));
  save.click();
  assert.deepEqual(pressed, ['delete']);
  const waiting = mount(button({ label: 'Save or discard the take first', kind: 'primary', disabled: true, onPress: () => pressed.push('start') }));
  waiting.click();
  assert.deepEqual(pressed, ['delete']);
  assert.equal(nameOf(waiting), 'Save or discard the take first');
});

test('a chip that acts is a button, and one that describes is not', () => {
  const pressed: string[] = [];
  const offline = mount(chip({ text: 'Offline', icon: 'wifi-off', onPress: () => pressed.push('offline') }));
  assert.equal(offline.tagName, 'BUTTON');
  offline.click();
  assert.deepEqual(pressed, ['offline']);
  const metric = mount(chip({ text: 'Pitch', kind: 'pitch' }));
  assert.notEqual(metric.tagName, 'BUTTON');
  assert.equal(metric.textContent, 'Pitch');
});

test('the explain control is named for its metric and hands itself to the sheet as the opener', () => {
  const openers: HTMLElement[] = [];
  const control = mount(explainControl({ metric: 'pitch', word: true, onPress: o => openers.push(o) }));
  assert.equal(nameOf(control), 'Explain pitch');
  assert.equal(control.textContent, 'Explain');
  assert.equal(control.hasAttribute('title'), false);
  control.click();
  assert.deepEqual(openers, [control]);
});
