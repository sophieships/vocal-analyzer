// jsdom cases for Select mode and the delete prompts of the Recordings library (STUDIO.md,
// Library; DESIGN-COMPONENTS.md §5 Select bar and Confirm delete), driven through the booted
// shell against the fake server of studio_app_harness.mjs with the page clock fixed at 14 Oct
// 2026: the desktop list opening its latest recording, Select mode with Compare, the Select
// bar's Delete, and a row's trash. The other library states are studio_library_states.mjs.
//
// Usage: node studio_library_select.mjs <case>   (prints "OK" on success)

process.env.TZ = 'UTC';

import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import {
  FOUR,
  at,
  buttonNamed,
  library,
  rowNames,
  text,
  visible,
} from './studio_library_fixture.mjs';
import {
  FakeServer,
  answerDeletePrompt,
  deletePrompt,
  drain,
  libRow,
  openSessions,
  pressTrash,
  runCase,
  setHash,
  undoBar,
} from './studio_app_harness.mjs';

exitOnUnhandledRejection();

// From 1024 px the list is the reading's rail: a list with nothing open opens its latest
// recording, the URL carries it without a history entry, and its row is marked current.
async function desktopOpensLatest() {
  const server = new FakeServer(FOUR);
  const { window, doc } = await at(server, 'recordings', true);
  assert.strictEqual(window.location.hash, '#recordings/s1', 'the latest recording opens');
  assert.strictEqual(window.history.length, 1, 'the URL is replaced');
  assert.strictEqual(doc.getElementById('dashboard').dataset.studioPage, 'report');
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  assert.strictEqual(
    libRow(doc, 's1').querySelector('.va-row__main').getAttribute('aria-current'),
    'page',
    'its row is marked current'
  );
  // Deleting the open recording opens the next latest in its place.
  pressTrash(doc, libRow(doc, 's1'));
  answerDeletePrompt(doc);
  await drain();
  assert.strictEqual(server.count('DELETE', '/api/v1/sessions/s1'), 1);
  assert.strictEqual(window.location.hash, '#recordings/s2', 'the next latest opens');
  assert.deepStrictEqual(openSessions(doc), ['s2']);
}

// Select swaps the header for "Select recordings" with Cancel, hides the search and filter, turns
// the rows into checkboxes and shows the Select bar; Compare, with exactly two selected, opens the
// compare view, older take first. Cancel and Escape leave Select mode with focus on Select.
async function selectMode() {
  const { window, doc } = await at(new FakeServer(FOUR));
  const bar = library(doc).querySelector('.va-select-bar');
  assert.ok(bar.hidden, 'the Select bar waits for Select mode');
  buttonNamed(doc, 'Select').click();
  await drain(2);
  const heads = [...library(doc).querySelectorAll('.va-library__head')].filter(visible);
  assert.deepStrictEqual(
    heads.map((h) => text(h.querySelector('h1'))),
    ['Select recordings']
  );
  assert.strictEqual(
    doc.activeElement,
    buttonNamed(doc, 'Cancel'),
    'the header offers Cancel, which takes the focus'
  );
  assert.ok(!visible(library(doc).querySelector('.va-search')), 'the search is away');
  assert.ok(!buttonNamed(doc, 'Add recording'), 'Add recording is away');
  assert.ok(visible(bar), 'the Select bar shows');
  assert.strictEqual(bar.getAttribute('role'), 'toolbar');
  assert.strictEqual(text(bar.querySelector('.va-select-bar__count')), '0 selected');
  assert.ok(
    buttonNamed(doc, 'Compare').disabled && buttonNamed(doc, 'Delete').disabled,
    'nothing selected, nothing to do'
  );
  assert.ok(
    doc.querySelector('body > nav.va-tabbar').hidden,
    "the Select bar takes the tab bar's place"
  );
  const main = (id) => libRow(doc, id).querySelector('.va-row__main');
  assert.strictEqual(main('s1').getAttribute('role'), 'checkbox');
  assert.strictEqual(main('s1').getAttribute('aria-checked'), 'false');
  assert.strictEqual(libRow(doc, 's1').querySelector('.va-row__delete'), null, 'the trash is away');
  main('s1').click();
  await drain(2);
  assert.strictEqual(main('s1').getAttribute('aria-checked'), 'true');
  assert.strictEqual(doc.activeElement, main('s1'), 'focus stays on the toggled row');
  assert.strictEqual(text(bar.querySelector('.va-select-bar__count')), '1 selected');
  assert.ok(
    buttonNamed(doc, 'Compare').disabled && !buttonNamed(doc, 'Delete').disabled,
    'one selected: Delete only'
  );
  main('s2').click();
  await drain(2);
  assert.strictEqual(text(bar.querySelector('.va-select-bar__count')), '2 selected');
  assert.ok(!buttonNamed(doc, 'Compare').disabled, 'two selected: Compare');
  assert.strictEqual(window.location.hash, '#recordings', 'selecting opens nothing');
  buttonNamed(doc, 'Compare').click();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings/s2/vs/s1', 'the older take first');
  assert.ok(doc.getElementById('studio-compare'), 'the compare view opens');
  assert.ok(bar.hidden, 'Compare leaves Select mode');

  await setHash(window, 'recordings');
  buttonNamed(doc, 'Select').click();
  await drain(2);
  main('s3').click();
  buttonNamed(doc, 'Cancel').click();
  await drain(2);
  assert.ok(bar.hidden, 'Cancel leaves Select mode');
  assert.ok(!doc.querySelector('body > nav.va-tabbar').hidden, 'the tab bar is back');
  assert.strictEqual(main('s3').getAttribute('role'), null, 'rows open again');
  assert.strictEqual(doc.activeElement, buttonNamed(doc, 'Select'), 'focus returns to Select');
  buttonNamed(doc, 'Select').click();
  await drain(2);
  main('s3').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  await drain(2);
  assert.ok(bar.hidden, 'Escape leaves Select mode');
  assert.strictEqual(doc.activeElement, buttonNamed(doc, 'Select'));
  // Leaving the page leaves Select mode too.
  buttonNamed(doc, 'Select').click();
  await setHash(window, 'progress');
  await setHash(window, 'recordings');
  assert.ok(bar.hidden, 'another page ends Select mode');
}

// The Select bar's Delete asks with the count in words and the months spanned; Cancel, which takes
// the focus, sends nothing. Delete sends every delete at once and leaves Select mode.
async function selectDelete() {
  const server = new FakeServer(FOUR);
  const { window, doc } = await at(server);
  buttonNamed(doc, 'Select').click();
  await drain(2);
  const main = (id) => libRow(doc, id).querySelector('.va-row__main');
  main('s1').click();
  main('s2').click();
  await drain(2);
  buttonNamed(doc, 'Delete').click();
  await drain(2);
  let prompt = deletePrompt(doc);
  assert.strictEqual(text(prompt.querySelector('.va-sheet__title')), 'Delete 2 recordings?');
  assert.strictEqual(
    text(prompt.querySelector('.va-sheet__body')),
    "Two recordings from October. Their audio and their readings are deleted. This can't be undone."
  );
  assert.deepStrictEqual([...prompt.querySelectorAll('.va-confirm__actions button')].map(text), [
    'Cancel',
    'Delete',
  ]);
  assert.strictEqual(text(doc.activeElement), 'Cancel', 'Cancel takes the focus');
  answerDeletePrompt(doc, 'Cancel');
  await drain(2);
  assert.strictEqual(deletePrompt(doc), null);
  assert.strictEqual(
    server.calls.filter((c) => c.method === 'DELETE').length,
    0,
    'Cancel sends nothing'
  );
  assert.strictEqual(
    text(library(doc).querySelector('.va-select-bar__count')),
    '2 selected',
    'the selection stays'
  );
  main('s4').click();
  await drain(2);
  buttonNamed(doc, 'Delete').click();
  await drain(2);
  prompt = deletePrompt(doc);
  assert.strictEqual(text(prompt.querySelector('.va-sheet__title')), 'Delete 3 recordings?');
  assert.strictEqual(
    text(prompt.querySelector('.va-sheet__body')),
    "Three recordings from Dec 30, 2025 to Oct 13. Their audio and their readings are deleted. This can't be undone."
  );
  answerDeletePrompt(doc);
  await drain();
  assert.deepStrictEqual(
    server.calls
      .filter((c) => c.method === 'DELETE')
      .map((c) => c.path)
      .sort(),
    ['/api/v1/sessions/s1', '/api/v1/sessions/s2', '/api/v1/sessions/s4'],
    'every delete is sent at once'
  );
  assert.deepStrictEqual(rowNames(doc), [
    'A very long label that names the room, the microphone and the hour of the take',
  ]);
  assert.ok(library(doc).querySelector('.va-select-bar').hidden, 'Delete leaves Select mode');
  assert.strictEqual(doc.activeElement, buttonNamed(doc, 'Select'), 'focus returns to Select');
  assert.strictEqual(window.location.hash, '#recordings');
}

// A row's trash asks for that recording by name and caption; Delete sends it at once, the row
// leaves, and focus moves to the row now in its place.
async function rowDelete() {
  const server = new FakeServer(FOUR);
  const { doc } = await at(server);
  pressTrash(doc, libRow(doc, 's2'));
  await drain(2);
  const prompt = deletePrompt(doc);
  assert.strictEqual(text(prompt.querySelector('.va-sheet__title')), 'Delete this recording?');
  assert.strictEqual(
    text(prompt.querySelector('.va-sheet__body')),
    "reading-week-6, Oct 7, 1:05. Its audio and its reading are deleted. This can't be undone."
  );
  assert.strictEqual(text(doc.activeElement), 'Cancel', 'Cancel takes the focus');
  answerDeletePrompt(doc);
  await drain();
  assert.strictEqual(
    server.count('DELETE', '/api/v1/sessions/s2'),
    1,
    'Delete sends the delete at once'
  );
  assert.strictEqual(libRow(doc, 's2'), null, 'the row leaves');
  assert.strictEqual(
    doc.activeElement,
    libRow(doc, 's3').querySelector('.va-row__main'),
    'focus moves to the row now in its place'
  );
  assert.strictEqual(undoBar(doc), null, 'no Undo bar');
}

runCase(
  {
    'desktop-opens-latest': desktopOpensLatest,
    'select-mode': selectMode,
    'select-delete': selectDelete,
    'row-delete': rowDelete,
  },
  process.argv[2]
);
