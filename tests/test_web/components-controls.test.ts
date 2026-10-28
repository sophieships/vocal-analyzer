// Render tests for the Button, Field, Select, Segmented, Switch, Chip, Radio option, Stepper,
// Start choice, Explain control, Save status, Band editor, Summary row, Empty state, Skeleton and
// Delta in web/app/components/: roles, names and states, and what each does when pressed, typed into or
// stepped with the keyboard.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { button } from '../../web/app/components/button';
import { chip } from '../../web/app/components/chip';
import { delta } from '../../web/app/components/delta';
import { emptyState } from '../../web/app/components/empty-state';
import { explainControl } from '../../web/app/components/explain-control';
import { numberField } from '../../web/app/components/field';
import { select } from '../../web/app/components/select';
import { summaryLink, summaryRow } from '../../web/app/components/summary-row';
import { radioGroup } from '../../web/app/components/radio-option';
import { saveStatus } from '../../web/app/components/save-status';
import { segmented } from '../../web/app/components/segmented';
import { bandEditor, type BandEditorProps } from '../../web/app/components/band-editor';
import { skeleton } from '../../web/app/components/skeleton';
import { startChoice } from '../../web/app/components/start-choice';
import { stepper } from '../../web/app/components/stepper';
import { switchControl } from '../../web/app/components/switch';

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

function describedBy(node: Element): string[] {
  return (node.getAttribute('aria-describedby') || '').split(' ').filter(Boolean)
    .map(id => doc.getElementById(id)!.textContent!);
}

const key = (node: Element, name: string, shiftKey = false) => {
  node.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: name, shiftKey, bubbles: true }));
  node.dispatchEvent(new dom.window.KeyboardEvent('keyup', { key: name, shiftKey, bubbles: true }));
};

const settle = () => new Promise(r => setImmediate(r));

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

test('a field with an invalid value says why under it and saves nothing', () => {
  const saved: number[] = [];
  const field = mount(numberField({
    label: 'Band low edge', unit: 'Hz', value: 165, onSave: v => saved.push(v),
    validate: v => (Number.isFinite(v) && v < 255 ? null : 'Not saved: your band is still 165–255 Hz'),
  }));
  const input = field.querySelector('input')!;
  assert.equal(nameOf(input), 'Band low edge');
  assert.deepEqual(describedBy(input), ['Hz']);

  input.value = '300';
  input.dispatchEvent(new dom.window.Event('change'));
  assert.equal(input.getAttribute('aria-invalid'), 'true');
  assert.deepEqual(describedBy(input), ['Hz', 'Not saved: your band is still 165–255 Hz']);
  input.value = '';
  input.dispatchEvent(new dom.window.Event('change'));
  assert.deepEqual(saved, []);

  input.value = '170';
  input.dispatchEvent(new dom.window.Event('change'));
  assert.equal(input.getAttribute('aria-invalid'), 'false');
  assert.deepEqual(describedBy(input), ['Hz']);
  assert.deepEqual(saved, [170]);
});

test('radio options choose with a press or the arrow keys, with one tab stop', () => {
  const changes: string[] = [];
  const preview = doc.createElement('span');
  const group = mount(radioGroup({ label: 'Profile', value: 'feminine', onChange: v => changes.push(v), options: [
    { value: 'feminine', label: 'Feminine', caption: '165–255 Hz', preview },
    { value: 'androgynous', label: 'Androgynous', caption: '145–175 Hz', preview: doc.createElement('span') },
    { value: 'tracking', label: 'Tracking only', caption: 'No band' }] }));
  const radios = [...group.querySelectorAll('[role="radio"]')] as HTMLElement[];
  const checked = () => radios.filter(r => r.getAttribute('aria-checked') === 'true').map(nameOf);
  const stops = () => radios.filter(r => r.tabIndex === 0).map(nameOf);
  assert.equal(group.getAttribute('role'), 'radiogroup');
  assert.deepEqual(checked(), ['Feminine']);
  assert.deepEqual(describedBy(radios[0]), ['165–255 Hz']);
  assert.equal(radios[2].querySelector('.va-radio__preview'), null);

  radios[0].dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
  assert.deepEqual(checked(), ['Tracking only']);
  assert.deepEqual(stops(), ['Tracking only']);
  assert.equal(doc.activeElement, radios[2]);
  radios[1].click();
  assert.deepEqual(checked(), ['Androgynous']);
  assert.deepEqual(changes, ['tracking', 'androgynous']);
});

test('radio rows with nothing chosen keep one tab stop on the first, and choosing it reports it', () => {
  const changes: string[] = [];
  const group = mount(radioGroup({ label: 'Profile', value: '', rows: true, onChange: v => changes.push(v), options: [
    { value: 'feminine', label: 'Feminine' }, { value: 'masculine', label: 'Masculine' }] }));
  const radios = [...group.querySelectorAll('[role="radio"]')] as HTMLElement[];
  assert.ok(group.classList.contains('va-radio-group--rows'));
  assert.deepEqual(radios.map(r => r.getAttribute('aria-checked')), ['false', 'false']);
  assert.deepEqual(radios.map(r => r.tabIndex), [0, -1]);
  radios[0].click();
  assert.deepEqual(changes, ['feminine']);
});

test('the stepper marks the current step and says each step\'s state', () => {
  const steps = mount(stepper({ label: 'Assessment', steps: ['Hum', 'Read', 'Speak'], current: 1 }));
  const items = [...steps.querySelectorAll('li')];
  assert.deepEqual(items.map(li => li.textContent), ['Hum, done', 'Read, current step', 'Speak, upcoming']);
  assert.deepEqual(items.map(li => li.getAttribute('aria-current')), [null, 'step', null]);
});

test('a stepper given which steps are done marks those, in any order, and none current at -1', () => {
  const out = mount(stepper({ label: 'Session', steps: ['Hum', 'Read', 'Speak'], current: 1, done: [false, false, true] }));
  assert.deepEqual([...out.querySelectorAll('li')].map(li => li.textContent), ['Hum, upcoming', 'Read, current step', 'Speak, done']);
  const finished = mount(stepper({ label: 'Session', steps: ['Hum', 'Read'], current: -1, done: [true, true] }));
  assert.deepEqual([...finished.querySelectorAll('li')].map(li => li.textContent), ['Hum, done', 'Read, done']);
  assert.equal(finished.querySelector('[aria-current]'), null);
});

test('a start choice is one button named by its title, described by its caption, that runs on press', () => {
  const pressed: string[] = [];
  const choice = mount(startChoice({ icon: 'mic', title: 'Practise live', caption: 'Uses your microphone.',
    onPress: () => pressed.push('practice') }));
  assert.equal(nameOf(choice), 'Practise live');
  assert.equal(doc.getElementById(choice.getAttribute('aria-describedby')!)!.textContent, 'Uses your microphone.');
  assert.equal(choice.querySelectorAll('button').length, 0);
  choice.click();
  assert.deepEqual(pressed, ['practice']);
});

test('the save status says Saving, then Saved, and a failure offers Retry and what is in effect', async () => {
  const save = saveStatus();
  mount(save.root);
  assert.equal(save.root.getAttribute('role'), 'status');
  save.saving();
  assert.equal(save.root.textContent, 'Saving…');
  save.saved();
  assert.equal(save.root.textContent, 'Saved');
  const retries: string[] = [];
  save.failed('Your band is still 165–255 Hz.', () => retries.push('retry'));
  assert.equal(save.root.textContent, "Didn't save·RetryYour band is still 165–255 Hz.");
  (save.root.querySelector('button') as HTMLButtonElement).click();
  assert.deepEqual(retries, ['retry']);
});

function editor(overrides: Partial<BandEditorProps> = {}) {
  const commits: Array<{ low: number; high: number }> = [];
  const props: BandEditorProps = {
    metric: 'pitch', name: 'Pitch', detail: 'median pitch', unit: 'Hz', scale: { min: 80, max: 320 },
    limits: { min: 80, max: 320 }, step: 1, band: { low: 165, high: 255 }, reference: null, last: null,
    caption: 'From your feminine reference profile.', note: null, validate: () => null,
    onCommit: band => commits.push(band), onExplain() {}, reset: null, status: doc.createElement('span'),
    ...overrides,
  };
  return { node: mount(bandEditor(props)), commits };
}

test('a band handle steps by one with an arrow and ten with Shift, and saves once the keys settle', async () => {
  const { node, commits } = editor();
  const low = node.querySelector('[role="slider"]') as HTMLElement;
  assert.equal(nameOf(low), 'Pitch band, low edge');
  assert.equal(low.getAttribute('aria-valuetext'), '165 Hz');
  key(low, 'ArrowRight');
  assert.equal(low.getAttribute('aria-valuenow'), '166');
  key(low, 'ArrowRight', true);
  assert.equal(low.getAttribute('aria-valuenow'), '176');
  key(low, 'ArrowLeft');
  assert.equal((node.querySelector('input') as HTMLInputElement).value, '175');
  assert.deepEqual(commits, []);
  await new Promise(r => setTimeout(r, 450));
  assert.deepEqual(commits, [{ low: 175, high: 255 }]);
});

test('a band handle stops one step short of the other edge and at the limits', () => {
  const { node } = editor({ band: { low: 250, high: 255 }, limits: { min: 80, max: 260 } });
  const [low, high] = node.querySelectorAll('[role="slider"]') as unknown as HTMLElement[];
  key(low, 'ArrowRight', true);
  assert.equal(low.getAttribute('aria-valuenow'), '254');
  key(high, 'ArrowRight', true);
  assert.equal(high.getAttribute('aria-valuenow'), '260');
  assert.equal(high.getAttribute('aria-valuemax'), '260');
});

test('a band typed into a field saves, and one the check refuses says why and saves nothing', () => {
  const { node, commits } = editor({
    validate: band => (band.low < band.high ? null : 'Not saved: your band is still 165–255 Hz'),
  });
  const [low, high] = node.querySelectorAll('input') as unknown as HTMLInputElement[];
  assert.equal(nameOf(high), 'Pitch band, high edge');
  low.value = '300';
  low.dispatchEvent(new dom.window.Event('change'));
  assert.equal(node.querySelector('.va-field__message')!.textContent, 'Not saved: your band is still 165–255 Hz');
  assert.deepEqual(commits, []);
  low.value = '150';
  low.dispatchEvent(new dom.window.Event('change'));
  assert.deepEqual(commits, [{ low: 150, high: 255 }]);
  assert.equal(node.querySelector('[role="slider"]')!.getAttribute('aria-valuenow'), '150');
});

test('the segmented control presses the chosen segment and reports a new choice once', () => {
  const changes: string[] = [];
  const group = mount(segmented({ label: 'Feedback', value: 'guide', onChange: v => changes.push(v), options: [
    { value: 'guide', label: 'Guide' }, { value: 'glance', label: 'Glance' }, { value: 'blind', label: 'Blind' }] }));
  const pressed = () => [...group.querySelectorAll('[aria-pressed="true"]')].map(b => b.textContent);
  assert.equal(group.getAttribute('role'), 'group');
  assert.equal(nameOf(group), 'Feedback');
  assert.deepEqual(pressed(), ['Guide']);
  (group.querySelectorAll('button')[2] as HTMLButtonElement).click();
  (group.querySelectorAll('button')[2] as HTMLButtonElement).click();
  assert.deepEqual(pressed(), ['Blind']);
  assert.deepEqual(changes, ['blind']);
  assert.throws(() => segmented({ label: 'One', value: 'a', onChange() {}, options: [{ value: 'a', label: 'A' }] }), RangeError);
});

test('the switch is named by its label, and says Saved once the save resolves', async () => {
  const saved: boolean[] = [];
  const row = mount(switchControl({ label: 'Reference ranges', checked: false, onChange: async c => { saved.push(c); } }));
  const control = row.querySelector('[role="switch"]') as HTMLButtonElement;
  const status = row.querySelector('[role="status"]')!;
  assert.equal(nameOf(control), 'Reference ranges');
  assert.equal(control.getAttribute('aria-checked'), 'false');
  control.click();
  assert.equal(control.getAttribute('aria-checked'), 'true');
  await settle();
  assert.deepEqual(saved, [true]);
  assert.equal(status.textContent, 'Saved');
});

test('a switch whose save fails turns back and says it was not saved', async () => {
  const row = mount(switchControl({ label: 'Reference ranges', checked: true, onChange: async () => { throw new Error('the server did not answer'); } }));
  const control = row.querySelector('[role="switch"]') as HTMLButtonElement;
  control.click();
  await settle();
  assert.equal(control.getAttribute('aria-checked'), 'true');
  assert.equal(row.querySelector('[role="status"]')!.textContent, 'Not saved: the server did not answer');
});

test('a switch given the caller\'s status writes nothing into it and shows it beside the switch', async () => {
  const kept = document.createElement('span');
  kept.textContent = 'Saving…';
  const row = mount(switchControl({ label: 'Studio', checked: false, status: kept, onChange: async () => {} }));
  const control = row.querySelector('[role="switch"]') as HTMLButtonElement;
  control.click();
  await settle();
  assert.equal(control.getAttribute('aria-checked'), 'true');
  assert.equal(kept.textContent, 'Saving…');
  assert.equal(control.nextElementSibling, kept);
  assert.equal(row.querySelectorAll('.va-switch__status').length, 0);
});

test('an empty state offers at most its one action, as the Primary', () => {
  const pressed: string[] = [];
  const first = mount(emptyState({ title: 'Start with one short recording.', body: 'Read aloud for about 30 seconds.',
    action: { label: 'Record a reading', onPress: () => pressed.push('record') }, note: 'Opens Practice with a passage to read.' }));
  const actions = [...first.querySelectorAll('button')];
  assert.deepEqual(actions.map(nameOf), ['Record a reading']);
  assert.ok(actions[0].classList.contains('va-btn--primary'));
  actions[0].click();
  assert.deepEqual(pressed, ['record']);
  assert.equal(first.querySelector('.va-empty__note')!.textContent, 'Opens Practice with a passage to read.');
  const history = mount(emptyState({ title: 'No takes yet', body: 'Your takes appear here after you stop one.' }));
  assert.equal(history.querySelectorAll('button').length, 0);
  assert.equal(history.querySelector('h2')!.textContent, 'No takes yet');
});

test('a skeleton is announced once as loading', () => {
  const loading = mount(skeleton({ shapes: ['standing', 'row', 'row'] }));
  assert.equal(loading.getAttribute('role'), 'status');
  assert.equal(loading.textContent, 'Loading your progress');
});

test('a delta carries a glyph beside its words, except a plain change without a band', () => {
  const toward = mount(delta({ kind: 'toward', text: '21 Hz toward your band since last time' }));
  assert.equal(toward.textContent, '21 Hz toward your band since last time');
  assert.equal(toward.querySelector('.va-delta__glyph')!.getAttribute('aria-hidden'), 'true');
  const plain = mount(delta({ kind: 'plain', text: '11 Hz higher than last time' }));
  assert.equal(plain.querySelector('.va-delta__glyph'), null);
});

test('the select shows the chosen option and reports a change', () => {
  const changes: string[] = [];
  const field = select({ label: 'Pitch search range', value: 'wide', onChange: v => changes.push(v), options: [
    { value: 'auto', label: 'Automatic' }, { value: 'wide', label: 'Wide, 50–800 Hz' }] });
  mount(field.root);
  assert.equal(nameOf(field.control), 'Pitch search range');
  assert.equal(field.control.selectedOptions[0].textContent, 'Wide, 50–800 Hz');
  field.control.value = 'auto';
  field.control.dispatchEvent(new dom.window.Event('change'));
  assert.deepEqual(changes, ['auto']);
});

test('a summary row on a phone names the values, opens its section in place and closes again', () => {
  const content = doc.createElement('p');
  content.textContent = 'Gender coding';
  const row = summaryRow({ id: 'settings-display', title: 'Display', content: [content] });
  mount(row.root);
  row.setSummary('Gender coding on, except in Studio. Resonance in Hz.');
  row.setCollapsible(true);
  const toggle = row.root.querySelector('button')!;
  const body = row.root.querySelector('.va-summary__body') as HTMLElement;
  assert.equal(nameOf(row.root), 'Display');
  assert.equal(toggle.textContent, 'DisplayGender coding on, except in Studio. Resonance in Hz.');
  assert.equal(toggle.getAttribute('aria-expanded'), 'false');
  assert.equal(doc.getElementById(toggle.getAttribute('aria-controls')!), body);
  assert.equal(body.hidden, true);
  toggle.click();
  assert.equal(toggle.getAttribute('aria-expanded'), 'true');
  assert.equal(body.hidden, false);
  toggle.click();
  assert.equal(body.hidden, true);
});

test('a summary row elsewhere is a plain heading over an open section', () => {
  const row = summaryRow({ id: 'settings-layout', title: 'Layout and setup', content: [] });
  mount(row.root);
  row.setCollapsible(true);
  row.setCollapsible(false);
  assert.equal(row.root.querySelector('button'), null);
  assert.equal(row.root.querySelector('h2')!.textContent, 'Layout and setup');
  assert.equal((row.root.querySelector('.va-summary__body') as HTMLElement).hidden, false);
});

test('a summary link leads on, opening the guide in a new tab', () => {
  const link = mount(summaryLink({ title: 'Help', summary: 'Recording tips.', href: '/docs/', newTab: true }));
  assert.equal(link.getAttribute('href'), '/docs/');
  assert.equal(link.getAttribute('target'), '_blank');
  assert.equal(link.getAttribute('rel'), 'noopener');
  assert.equal(link.textContent, 'HelpRecording tips.');
});
