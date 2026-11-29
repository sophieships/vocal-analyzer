// Render tests for the feedback components in web/app/components/: the Notice, the Undo bar,
// the bottom sheet with its Confirm and Explain sheets, the Evidence tier, and the
// length-cap Warning notice.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { evidence } from '../../web/app/application/catalog.json';
import { confirmSheet } from '../../web/app/components/confirm-sheet';
import { openExplainSheet } from '../../web/app/components/explain-sheet';
import { notice, setNoticeProgress } from '../../web/app/components/notice';
import { offlineNoticeSlot } from '../../web/app/components/offline-notice';
import { openSheet } from '../../web/app/components/sheet';
import { undoBar } from '../../web/app/components/undo-bar';
import { lengthCapAsk } from '../../web/app/length-cap-notice';

// The components touch the document only when called, so the page can come after the imports.
const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
const dom = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, getComputedStyle: dom.window.getComputedStyle });
const doc = dom.window.document as Document;

function opener(): HTMLButtonElement {
  const node = doc.createElement('button');
  node.textContent = 'Open';
  doc.body.replaceChildren(node);
  node.focus();
  return node;
}
const dialog = () => doc.querySelector<HTMLElement>('[role="dialog"]');
const press = (key: string, shiftKey = false) =>
  doc.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key, shiftKey, bubbles: true }));
const buttonsOf = (root: Element) => [...root.querySelectorAll('button')].map(b => b.textContent);

test('a notice is an alert only for an error, and keeps its actions in the given order', () => {
  const roles = (['progress', 'warning', 'error', 'offline', 'finished'] as const)
    .map(kind => notice({ kind, title: kind }).getAttribute('role'));
  assert.deepEqual(roles, ['status', 'status', 'alert', 'status', 'status']);

  const pressed: string[] = [];
  const node = notice({ kind: 'warning', title: 'Check the take', caption: 'It was cut short.', actions: [
    { label: 'Save and analyze', onPress: () => pressed.push('save') },
    { label: 'Discard', kind: 'quiet', onPress: () => pressed.push('discard') },
  ] });
  assert.equal(node.querySelector('.va-notice__title')!.textContent, 'Check the take');
  assert.equal(node.querySelector('.va-notice__caption')!.textContent, 'It was cut short.');
  assert.deepEqual(buttonsOf(node), ['Save and analyze', 'Discard']);
  node.querySelectorAll('button')[1].click();
  assert.deepEqual(pressed, ['discard']);
  assert.throws(() => notice({ kind: 'error', title: 'x', actions: [
    { label: 'a', onPress() {} }, { label: 'b', onPress() {} }, { label: 'c', onPress() {} },
  ] }), RangeError);
});

test('a progress notice carries a bar that moves in place with its caption', () => {
  const node = notice({ kind: 'progress', title: 'Analyzing your take', caption: 'Waiting', fraction: 0.354 });
  const bar = node.querySelector('[role="progressbar"]')!;
  assert.equal(bar.getAttribute('aria-label'), 'Analyzing your take');
  assert.equal(bar.getAttribute('aria-valuenow'), '35');
  setNoticeProgress(node, 1.2, 'Analyzing, step 3 of 4');
  assert.equal(node.querySelector('[role="progressbar"]'), bar);
  assert.equal(bar.getAttribute('aria-valuenow'), '100');
  assert.equal((bar.firstElementChild as HTMLElement).style.width, '100%');
  assert.equal(node.querySelector('.va-notice__caption')!.textContent, 'Analyzing, step 3 of 4');
  assert.equal(notice({ kind: 'finished', title: 'Done' }).querySelector('[role="progressbar"]'), null);
});

test('a progress update with the same caption leaves the live region\'s text alone', async () => {
  const node = notice({ kind: 'progress', title: 'Analyzing your take', caption: 'Transcribing, step 2 of 4', fraction: 0.35 });
  doc.body.replaceChildren(node);
  const changes: MutationRecord[] = [];
  const observer = new dom.window.MutationObserver((records: MutationRecord[]) => changes.push(...records));
  observer.observe(node.querySelector('.va-notice__caption')!, { childList: true, characterData: true, subtree: true });
  setNoticeProgress(node, 0.5, 'Transcribing, step 2 of 4');
  await new Promise(r => setImmediate(r));
  assert.equal(changes.length, 0);
  assert.equal(node.querySelector('[role="progressbar"]')!.getAttribute('aria-valuenow'), '50');
  setNoticeProgress(node, 0.7, 'Analyzing, step 3 of 4');
  await new Promise(r => setImmediate(r));
  observer.disconnect();
  assert.equal(changes.length, 1);
  assert.equal(node.querySelector('.va-notice__caption')!.textContent, 'Analyzing, step 3 of 4');
});

test('the offline notice opens once when the connection drops, and Got it, the chip and the connection move it', () => {
  const header = doc.createElement('header');
  doc.body.replaceChildren(header);
  let online = true;
  const slot = offlineNoticeSlot(header, () => online);
  const shown = () => doc.querySelector('.va-notice--offline');
  slot.sync();
  assert.equal(shown(), null, 'online, nothing shows');
  online = false;
  slot.sync();
  assert.equal(header.nextElementSibling!.contains(shown()), true, 'it sits right after the header');
  assert.equal(shown()!.getAttribute('role'), 'status');
  assert.deepEqual([...shown()!.querySelectorAll('li')].map(li => li.textContent), [
    'Still works: Practice, analyzing, Recordings, Progress, Settings and backups.',
    'Waits for a connection: updates and Read more links.',
  ]);
  shown()!.querySelector('button')!.click();
  assert.equal(shown(), null, 'Got it closes it');
  slot.sync();
  assert.equal(shown(), null, 'it opens by itself only the first time');
  slot.reopen();
  assert.ok(shown(), 'the Offline chip opens it again');
  online = true;
  slot.sync();
  assert.equal(shown(), null, 'the connection coming back closes it');
  slot.reopen();
  assert.equal(shown(), null, 'online, the chip has nothing to open');
});

test('the confirm sheet puts Keep it first and focused, and only its own button confirms', async () => {
  const from = opener();
  const answer = confirmSheet({ title: 'Delete 2 stored files?', body: 'They cannot be recovered.', confirmLabel: 'Delete 2 stored files' });
  const sheet = dialog()!;
  assert.equal(sheet.getAttribute('aria-modal'), 'true');
  assert.equal(sheet.getAttribute('aria-label'), 'Delete 2 stored files?');
  assert.deepEqual(buttonsOf(sheet), ['Keep it', 'Delete 2 stored files']);
  assert.equal(doc.activeElement!.textContent, 'Keep it');
  [...sheet.querySelectorAll('button')][1].click();
  assert.equal(await answer, true);
  assert.equal(dialog(), null);
  assert.equal(doc.activeElement, from, 'focus returns to the opener');
});

test('Esc, the scrim and Keep it each close the confirm sheet and keep the data', async () => {
  const ways: Record<string, () => void> = {
    escape: () => press('Escape'),
    scrim: () => doc.querySelector<HTMLElement>('.va-scrim')!.click(),
    keep: () => doc.activeElement instanceof dom.window.HTMLElement && (doc.activeElement as HTMLElement).click(),
  };
  const answers: Record<string, boolean> = {};
  for (const [way, close] of Object.entries(ways)) {
    opener();
    const answer = confirmSheet({ title: 'Discard this take?', body: 'It is deleted for good.', confirmLabel: 'Discard the take' });
    close();
    answers[way] = await answer;
    assert.equal(dialog(), null, way + ' removes the sheet');
  }
  assert.deepEqual(answers, { escape: false, scrim: false, keep: false });
});

test('Tab and Shift+Tab stay inside an open sheet', () => {
  opener();
  void confirmSheet({ title: 'Delete now?', body: 'Gone for good.', confirmLabel: 'Delete now' });
  press('Tab');
  assert.equal(doc.activeElement!.textContent, 'Delete now');
  press('Tab');
  assert.equal(doc.activeElement!.textContent, 'Keep it', 'Tab from the last control wraps to the first');
  press('Tab', true);
  assert.equal(doc.activeElement!.textContent, 'Delete now', 'Shift+Tab from the first wraps to the last');
  press('Escape');
});

test('Tab reaches an editable textarea and skips a hidden control in a sheet', () => {
  const from = opener();
  const save = doc.createElement('button');
  const hidden = doc.createElement('div');
  hidden.hidden = true;
  hidden.append(doc.createElement('input'));
  const notes = doc.createElement('textarea');
  openSheet({ label: 'Notes', opener: from, content: [save, hidden, notes] });
  assert.equal(doc.activeElement, save);
  press('Tab');
  assert.equal(doc.activeElement, notes);
  press('Tab');
  assert.equal(doc.activeElement, save);
  press('Escape');
  assert.equal(doc.activeElement, from);
});

test('the explain sheet keeps its order and lights the catalog tier of each metric', () => {
  const read = (key: string) => {
    openExplainSheet({
      key, name: key === 'f0' ? 'Median pitch' : 'CPPS', hue: key === 'f0' ? 'pitch' : undefined,
      explanation: 'What it measures.', notIs: key === 'f0' ? 'A gender score.' : undefined, evidence,
      conditions: key === 'f0' ? ['Background noise'] : [], readMore: key === 'f0' ? '/docs/pitch' : null,
      setting: key === 'f0' ? { label: 'Pitch settings', onPress() {} } : undefined,
    }, opener());
    const sheet = dialog()!;
    const out = {
      order: [...sheet.children].map(child => child.className || child.tagName.toLowerCase()),
      lit: [...sheet.querySelectorAll('[data-lit]')].map(step => (step as HTMLElement).dataset.tier),
      steps: sheet.querySelectorAll('.va-evidence__step').length,
      evidence: sheet.querySelector('.va-evidence__label')!.textContent,
      links: buttonsOf(sheet).concat([...sheet.querySelectorAll('a')].map(a => a.getAttribute('aria-label')!)),
    };
    press('Escape');
    return out;
  };
  const pitch = read('f0');
  assert.deepEqual(pitch.order, [
    'va-sheet__handle', 'va-sheet__title', 'va-sheet__body', 'va-explain-sheet__section',
    'va-evidence', 'va-explain-sheet__section', 'va-explain-sheet__links',
  ]);
  assert.deepEqual(pitch.lit, ['externally anchored']);
  assert.equal(pitch.steps, 5);
  assert.equal(pitch.evidence, 'Evidence: Externally anchored');
  assert.deepEqual(pitch.links, ['Pitch settings', 'Read more about Median pitch in the user guide (opens in a new tab)']);

  const cpps = read('cpps_db');
  assert.deepEqual(cpps.order, ['va-sheet__handle', 'va-sheet__title', 'va-sheet__body', 'va-evidence']);
  assert.deepEqual(cpps.lit, ['continuity-tested']);
  assert.equal(cpps.evidence, 'Evidence: Continuity-tested');
});

// A metric row (label with its Explain control, then the value under it) laid out at `top` px in a
// window of `width` x 900 px; jsdom has no layout, so the boxes and the media query are stubbed.
function explainedRow(width: number, top: number) {
  const win = dom.window as unknown as { innerWidth: number; innerHeight: number; matchMedia(query: string): { matches: boolean } };
  win.innerWidth = width;
  win.innerHeight = 900;
  win.matchMedia = query => ({ matches: query === '(min-width: 640px)' && width >= 640 });
  const box = (left: number, y: number, w: number, h: number) => () =>
    ({ left, right: left + w, top: y, bottom: y + h, width: w, height: h, x: left, y }) as DOMRect;
  const row = doc.createElement('div');
  const button = doc.createElement('button');
  row.append(button);
  doc.body.replaceChildren(row);
  row.getBoundingClientRect = box(440, top, 900, 120);
  button.getBoundingClientRect = box(500, top, 28, 28);
  const scrolled: string[] = [];
  row.scrollIntoView = () => { scrolled.push(row.style.scrollMarginBottom); };
  return { row, button, scrolled };
}

test('the explain popover opens under or over the row it explains, never on the row', () => {
  const content = { key: 'pitch_expressiveness', name: 'Expressiveness', explanation: 'What it measures.', evidence };
  const high = explainedRow(1440, 200);
  openExplainSheet(content, high.button, high.row);
  assert.equal(dialog()!.style.getPropertyValue('--sheet-top'), '328px', 'under the row, whose foot is at 320 px');
  press('Escape');

  const low = explainedRow(1440, 600);
  openExplainSheet(content, low.button, low.row);
  assert.equal(dialog()!.style.getPropertyValue('--sheet-bottom'), '308px', 'over the row, whose top is 300 px above the foot');
  press('Escape');
});

test('the bottom sheet scrolls the row it explains above its top edge', () => {
  const content = { key: 'pitch_expressiveness', name: 'Expressiveness', explanation: 'What it measures.', evidence };
  const phone = explainedRow(390, 700);
  const prototype = dom.window.HTMLElement.prototype;
  const offsetHeight = Object.getOwnPropertyDescriptor(prototype, 'offsetHeight')!;
  Object.defineProperty(prototype, 'offsetHeight', { configurable: true, get() { return this.getAttribute('role') === 'dialog' ? 400 : 0; } });
  openExplainSheet(content, phone.button, phone.row);
  assert.equal(dialog()!.classList.contains('va-sheet--anchored'), false);
  assert.deepEqual(phone.scrolled, ['408px'], 'the row ends 8 px above the 400 px sheet');
  assert.equal(phone.row.style.scrollMarginBottom, '', 'the scroll margin is removed afterwards');
  press('Escape');

  const clear = explainedRow(390, 100);
  openExplainSheet(content, clear.button, clear.row);
  assert.deepEqual(clear.scrolled, [], 'a row already above the sheet stays put');
  press('Escape');
  Object.defineProperty(prototype, 'offsetHeight', offsetHeight);
});

test('the undo bar names what went, and reports when it is held', () => {
  const holds: boolean[] = [];
  let undone = 0;
  const bar = undoBar({ onUndo: () => { undone += 1; }, onHold: held => holds.push(held) });
  doc.body.replaceChildren(bar.root);
  assert.equal(bar.root.hidden, true);
  bar.show('Deleted 4 takes from today');
  assert.equal(bar.root.hidden, false);
  assert.equal(bar.root.getAttribute('role'), 'status');
  assert.equal(bar.root.textContent, 'Deleted 4 takes from todayUndo');
  bar.root.dispatchEvent(new dom.window.MouseEvent('mouseenter'));
  assert.equal(bar.root.hasAttribute('data-held'), true);
  bar.root.dispatchEvent(new dom.window.MouseEvent('mouseleave'));
  assert.equal(bar.root.hasAttribute('data-held'), false);
  bar.undoButton.click();
  assert.deepEqual(holds, [true, false]);
  assert.equal(undone, 1);
  bar.hide();
  assert.equal(bar.root.hidden, true);
});

test('the length-cap notice offers to continue first, then Cancel, and leaves on either', async () => {
  const host = doc.createElement('div');
  doc.body.replaceChildren(host);
  const ask = lengthCapAsk(node => host.append(node));
  const first = ask('This recording is 5 min 30 s long.', 300);
  const shown = host.querySelector('.va-notice--warning')!;
  assert.equal(shown.querySelector('.va-notice__title')!.textContent, 'This recording is 5 min 30 s long.');
  assert.deepEqual(buttonsOf(shown), ['Analyze the first 5 minutes', 'Cancel']);
  assert.equal(doc.activeElement!.textContent, 'Analyze the first 5 minutes');
  shown.querySelectorAll('button')[0].click();
  assert.equal(await first, true);
  assert.equal(host.childElementCount, 0);

  // The offer names the limit the refusal reported.
  const second = ask('This recording is 3 min long.', 90);
  assert.deepEqual(buttonsOf(host.querySelector('.va-notice--warning')!), ['Analyze the first 1 min 30 s', 'Cancel']);
  host.querySelectorAll('button')[1].click();
  assert.equal(await second, false);
  assert.equal(host.childElementCount, 0);
});
