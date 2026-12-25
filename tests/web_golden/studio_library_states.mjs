// jsdom cases for the states of the Recordings library at #recordings (LIBRARY.md;
// SYSTEM-STATES.md §2 and §4), driven through the booted shell against the fake server of
// studio_app_harness.mjs with the page clock fixed at Wednesday 14 Oct 2026, 12:00 UTC:
// loading, empty, list error, rows in week groups with their captions and pitch values, search
// and its no-match state, the filter, a row's upload and analysis states, a failure out of view,
// and an offline delete. Select mode, the delete prompts and the desktop list opening its latest
// recording are studio_library_select.mjs; a finished batch's summary is in
// studio_app_upload.mjs; the open reading's delete in studio_app_delete.mjs.
//
// Usage: node studio_library_states.mjs <case>   (prints "OK" on success)

process.env.TZ = 'UTC';

import assert from 'node:assert';
import { readFileSync } from 'node:fs';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import {
  FOUR,
  at,
  buttonNamed,
  headings,
  library,
  noticeTitles,
  rowNames,
  text,
  visible,
} from './studio_library_fixture.mjs';
import {
  FakeServer,
  boot,
  deleteRow,
  deletePrompt,
  drain,
  libRow,
  openSessions,
  runCase,
  setHash,
} from './studio_app_harness.mjs';
import { summary } from './studio_app_fixture.mjs';

exitOnUnhandledRejection();

// While the first list request runs, three skeleton rows stand in and say what is loading.
async function loading() {
  const server = new FakeServer(FOUR);
  let answer;
  const gate = new Promise((r) => {
    answer = r;
  });
  server.handlers.push(async (method, path) => {
    if (method === 'GET' && path === '/api/v1/sessions') await gate;
    return undefined;
  });
  const { doc } = await at(server);
  const skeleton = library(doc).querySelector('.va-skeleton');
  assert.strictEqual(skeleton.getAttribute('role'), 'status');
  assert.strictEqual(
    text(skeleton),
    'Loading your recordings',
    'the skeleton says what is loading'
  );
  assert.strictEqual(skeleton.querySelectorAll('.va-skeleton__row').length, 3);
  assert.deepStrictEqual(rowNames(doc), []);
  assert.strictEqual(text(library(doc).querySelector('.va-library__title')), 'Recordings');
  answer();
  await drain();
  assert.strictEqual(
    library(doc).querySelector('.va-skeleton'),
    null,
    'the rows replace the skeleton'
  );
  assert.strictEqual(rowNames(doc).length, 4);
}

// An empty library is one Empty state with Add recording, Open sample recording and a note on where
// added files go; the header's Add recording, the search and the filters wait for the first row.
async function empty() {
  const { doc } = await at(new FakeServer({ items: [] }));
  const state = library(doc).querySelector('.va-empty');
  assert.strictEqual(text(state.querySelector('.va-empty__title')), 'No recordings yet');
  assert.strictEqual(
    text(state.querySelector('.va-empty__body')),
    'Add a recording to see its pitch, resonance and expressiveness against your bands.'
  );
  assert.strictEqual(
    text(state.querySelector('.va-empty__note')),
    'Vocal Analyzer runs on this computer. It measures and saves the files you add here and sends them nowhere else.'
  );
  const actions = [...library(doc).querySelectorAll('button')].filter(visible).map(text);
  assert.deepStrictEqual(
    actions,
    ['Add recording', 'Open sample recording'],
    'the empty library offers the sample beside Add recording'
  );
  assert.strictEqual(
    library(doc).querySelector('.va-library__head button svg').dataset.icon,
    'upload',
    "the head's Add recording carries the upload icon, as Practice's Add a recording instead does"
  );
  assert.ok(!visible(library(doc).querySelector('.va-search')), 'no search without rows');
}

// The empty library's Open sample recording opens the sample's reading and lists it as a row with
// its pitch. Deleting the row unlists it in this browser, sends nothing to the server and brings
// the Empty state back.
async function sample() {
  const server = new FakeServer({ items: [] });
  server.handlers.push(async (method, path) =>
    path === '/sample/reading.json'
      ? new Response(readFileSync(new URL('../../web/app/sample/reading.json', import.meta.url)))
      : undefined
  );
  const { window, doc } = await at(server);
  buttonNamed(doc, 'Open sample recording').click();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings/sample');
  assert.strictEqual(text(doc.getElementById('reading-name')), 'Sample recording');
  await setHash(window, 'recordings');
  assert.deepStrictEqual(rowNames(doc), ['Sample recording']);
  assert.strictEqual(text(libRow(doc, 'sample').querySelector('.va-row__num')), '184 Hz');
  deleteRow(doc, 'sample');
  await drain();
  assert.deepStrictEqual(rowNames(doc), []);
  assert.ok(library(doc).querySelector('.va-empty'), 'the Empty state returns');
  assert.strictEqual(
    server.calls.filter((call) => call.method === 'DELETE').length,
    0,
    'nothing is deleted on the server'
  );
}

// Opened from another device, the empty library's note names the computer the files go to.
async function emptyOnAnotherHost() {
  const { doc } = await boot(new FakeServer({ items: [] }), {}, 'recordings', {
    origin: 'https://studio-mac.tail1234.ts.net',
  });
  const note = library(doc).querySelector('.va-empty__note');
  assert.strictEqual(
    text(note),
    'Vocal Analyzer runs on studio-mac.tail1234.ts.net. This browser sends the files you add to that computer, which measures and saves them.'
  );
  assert.deepStrictEqual(
    [...note.querySelectorAll('.va-host')].map(text),
    ['studio-mac.tail1234.ts.net.'],
    'the host and its full stop are one unit, so the name never breaks at its hyphen'
  );
}

// A failed first load is an error Notice with Try again, never the empty state; Try again
// loads the list.
async function listError() {
  const server = new FakeServer(new Error('network down'));
  const { doc } = await at(server);
  assert.deepStrictEqual(noticeTitles(doc), ["The library didn't load"]);
  assert.strictEqual(
    text(library(doc).querySelector('.va-notice__caption')),
    'Your recordings are still saved.'
  );
  assert.strictEqual(
    library(doc).querySelector('.va-empty'),
    null,
    'a failed load is not an empty library'
  );
  server.library = FOUR;
  buttonNamed(doc, 'Try again').click();
  await drain();
  assert.deepStrictEqual(noticeTitles(doc), [], 'the notice leaves once the list loads');
  assert.strictEqual(rowNames(doc).length, 4);
}

// Rows sit under ISO-week headings that start on Monday, newest first, then one heading per
// older month; each row reads its date and length (the time of day when another recording
// shares the day), its median pitch over an inline scale, and its trash. A phone's list opens
// nothing by itself.
async function rowsAndWeeks() {
  const server = new FakeServer(FOUR);
  server.handlers.push((method, path) => {
    if (method === 'GET' && path === '/api/v1/sessions')
      return jsonResponse({
        items: FOUR.items.map((s) => (s.id === 's2' ? { ...s, pitch_confidence: 'low' } : s)),
        targets: { pitch: { low: 165, high: 255 } },
        near_margins: { pitch: 1 },
        next_cursor: null,
      });
  });
  const { window, doc } = await at(server);
  assert.deepStrictEqual(headings(doc), [
    'This week Oct 12–18',
    'Last week Oct 5–11',
    'September',
    'December 2025',
  ]);
  assert.deepStrictEqual(rowNames(doc), [
    'Harbour reading',
    'reading-week-6',
    'A very long label that names the room, the microphone and the hour of the take',
    'Live take',
  ]);
  const captions = [...library(doc).querySelectorAll('.va-row__caption')].map(text);
  assert.deepStrictEqual(captions, [
    'Oct 13, 0:24',
    'Oct 7, 1:05',
    'Sep 20, 0:30',
    'Dec 30, 2025, 0:30',
  ]);
  const row = libRow(doc, 's1');
  assert.strictEqual(text(row.querySelector('.va-row__num')), '186 Hz');
  assert.ok(row.querySelector('.va-row__value .va-band-scale'), 'the value has its inline scale');
  const uncertain = libRow(doc, 's2').querySelector('.va-row__value');
  assert.ok(uncertain.querySelector('.bs-dot[data-confidence="low"]'));
  assert.strictEqual(
    text(uncertain.querySelector('.va-visually-hidden')),
    ', lower confidence, about 15 Hz under your band'
  );
  assert.strictEqual(libRow(doc, 's3').querySelector('.va-row__value'), null, 'no pitch, no value');
  assert.deepStrictEqual(
    [...row.querySelectorAll('.va-row__actions button')].map((node) =>
      node.getAttribute('aria-label')
    ),
    ['More actions for Harbour reading', 'Delete Harbour reading']
  );
  assert.strictEqual(library(doc).querySelector('.va-library__latest'), null, 'no Latest link');
  assert.strictEqual(window.location.hash, '#recordings', "a phone's list opens nothing");
}

// Two recordings on one day carry the time of day beside the date; a recording alone on its day
// does not.
async function sharedDayTimes() {
  const { doc } = await at(
    new FakeServer({
      items: [
        { ...summary('m1', '2026-10-13T19:42:00Z'), label: 'Evening', duration_seconds: 251 },
        { ...summary('m2', '2026-10-13T07:05:00Z'), label: 'Morning', duration_seconds: 61 },
        { ...summary('m3', '2026-10-12T07:05:00Z'), label: 'Alone', duration_seconds: 61 },
      ],
    })
  );
  const captions = [...library(doc).querySelectorAll('.va-row__caption')].map(text);
  assert.deepStrictEqual(captions, [
    'Oct 13, 7:42 pm, 4:11',
    'Oct 13, 7:05 am, 1:01',
    'Oct 12, 1:01',
  ]);
}

// #recordings alone opens no reading; a row opens #recordings/<id> and Back returns to the library.
async function routing() {
  const server = new FakeServer(FOUR);
  const { window, doc } = await at(server);
  assert.strictEqual(
    server.calls.filter((c) => /^\/api\/v1\/sessions\/s\d$/.test(c.path)).length,
    0,
    '#recordings loads no reading'
  );
  assert.strictEqual(doc.getElementById('dashboard').dataset.studioPage, 'library');
  libRow(doc, 's2').querySelector('.va-row__main').click();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings/s2');
  assert.strictEqual(doc.getElementById('dashboard').dataset.studioPage, 'report');
  assert.deepStrictEqual(openSessions(doc), ['s2']);
  window.history.back();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings');
  assert.strictEqual(doc.getElementById('dashboard').dataset.studioPage, 'library');
  assert.strictEqual(
    doc.activeElement,
    libRow(doc, 's2').querySelector('.va-row__main'),
    'focus returns to the opened row'
  );
}

// Search matches names (labels and filenames) and the dates the rows show, in any case; no match
// says so with Clear.
async function search() {
  const { window, doc } = await at(new FakeServer(FOUR));
  const input = library(doc).querySelector('.va-search__input');
  assert.strictEqual(input.getAttribute('placeholder'), 'Search names or dates');
  assert.strictEqual(input.getAttribute('aria-label'), 'Search recordings');
  const type = async (value) => {
    input.value = value;
    input.dispatchEvent(new window.Event('input', { bubbles: true }));
    await drain(2);
  };
  await type('READING');
  assert.deepStrictEqual(rowNames(doc), ['Harbour reading', 'reading-week-6']);
  assert.deepStrictEqual(
    headings(doc),
    ['This week Oct 12–18', 'Last week Oct 5–11'],
    'empty weeks drop out'
  );
  await type('oct 7');
  assert.deepStrictEqual(rowNames(doc), ['reading-week-6'], 'the date in the caption matches');
  await type('piano');
  assert.strictEqual(
    text(library(doc).querySelector('.va-library__none p')),
    'No recordings match “piano”.'
  );
  buttonNamed(doc, 'Clear').click();
  await drain(2);
  assert.strictEqual(input.value, '');
  assert.strictEqual(doc.activeElement, input, 'Clear returns focus to the search');
  assert.strictEqual(rowNames(doc).length, 4);
}

// The filter splits takes Practice saved from other recordings; the rows read alike.
async function filter() {
  const server = new FakeServer(FOUR);
  const { window, doc } = await at(server);
  const M = window.vaTestModules;
  M.installApplication({
    ...M.application,
    listPracticeRecords: async () => ({ items: [{ session_id: 's2' }], deleted_ids: [] }),
  });
  await setHash(window, 'settings');
  await setHash(window, 'recordings');
  const segment = (label) =>
    [...library(doc).querySelectorAll('.va-seg__btn')].find((b) => b.textContent === label);
  assert.deepStrictEqual([...library(doc).querySelectorAll('.va-seg__btn')].map(text), [
    'All',
    'Recordings',
    'Practice',
  ]);
  assert.strictEqual(segment('All').getAttribute('aria-pressed'), 'true');
  assert.strictEqual(text(libRow(doc, 's2').querySelector('.va-row__caption')), 'Oct 7, 1:05');
  segment('Practice').click();
  await drain(2);
  assert.deepStrictEqual(rowNames(doc), ['reading-week-6']);
  assert.strictEqual(segment('Practice').getAttribute('aria-pressed'), 'true');
  segment('Recordings').click();
  await drain(2);
  assert.deepStrictEqual(rowNames(doc), [
    'Harbour reading',
    'A very long label that names the room, the microphone and the hour of the take',
    'Live take',
  ]);
  M.installApplication({
    ...M.application,
    listPracticeRecords: async () => ({ items: [], deleted_ids: [] }),
  });
  await setHash(window, 'settings');
  await setHash(window, 'recordings');
  segment('Practice').click();
  await drain(2);
  assert.strictEqual(
    text(library(doc).querySelector('.va-library__none p')),
    'No practice takes yet.'
  );
}

// Files dropped on Studio are rows at the top of This week: Uploading until the server takes
// the file, Queued behind the files ahead of it until the analyzer reports, then Analyzing in
// the analyzer's words with the percentage it reports.
async function uploadRows() {
  const server = new FakeServer(FOUR);
  let take;
  const gate = new Promise((r) => {
    take = r;
  });
  server.handlers.push(async (method, path, init) => {
    if (method === 'POST' && path === '/api/v1/jobs') {
      await gate;
      return jsonResponse({ job_id: init.body.get('file').name.replace('.wav', '') });
    }
    return undefined;
  });
  const { window, doc, sources } = await at(server);
  const files = ['a.wav', 'b.wav'].map(
    (name) => new window.File(['RIFF'], name, { type: 'audio/wav' })
  );
  const drop = new window.Event('drop', { bubbles: true, cancelable: true });
  Object.defineProperty(drop, 'dataTransfer', { value: { files } });
  doc.dispatchEvent(drop);
  await drain();
  const jobRow = (id) => library(doc).querySelector(`.va-row[data-job-id="${id}"]`);
  const states = () =>
    [...library(doc).querySelectorAll('.va-row[data-job-id]')].map((r) => [
      text(r.querySelector('.va-row__name')),
      text(r.querySelector('.va-row__caption')),
      text(r.querySelector('.va-row__pct')),
    ]);
  assert.deepStrictEqual(states(), [
    ['a', 'Uploading', null],
    ['b', 'Uploading', null],
  ]);
  assert.strictEqual(headings(doc)[0], 'This week Oct 12–18');
  take();
  await drain();
  assert.deepStrictEqual(states(), [
    ['a', 'Queued', null],
    ['b', 'QueuedWaits for 1 other', null],
  ]);
  sources[0].emit(
    'progress',
    JSON.stringify({
      phase: 'analyzing',
      fraction: 0.2,
      message: 'Measuring resonance',
      filename: 'a.wav',
    })
  );
  await drain(2);
  assert.deepStrictEqual(states()[0], ['a', 'Measuring resonance', '20%']);
  const row = jobRow('a');
  const bar = row.querySelector('.va-row__progress');
  sources[0].emit(
    'progress',
    JSON.stringify({
      phase: 'analyzing',
      fraction: 0.64,
      message: 'Measuring pitch',
      filename: 'a.wav',
    })
  );
  await drain(2);
  assert.deepStrictEqual(states()[0], ['a', 'Measuring pitch', '64%']);
  assert.strictEqual(
    jobRow('a').querySelector('.va-row__bar > i').getAttribute('style'),
    'width:64%'
  );
  assert.ok(row.isConnected && !bar.isConnected, 'the progress slot is replaced, the row is kept');
  assert.strictEqual(
    jobRow('a').querySelector('button'),
    null,
    'the installed build offers no Cancel'
  );
}

// A batch's summary reports its failed file; Try again runs it alone, and when it fails again
// while its row is out of view an error Notice names the file. Show it focuses the row's Try
// again, and the row itself carries the reason.
async function failureOutOfView() {
  const server = new FakeServer(FOUR);
  server.handlers.push(async (method, path, init) => {
    if (method === 'POST' && path === '/api/v1/jobs')
      return jsonResponse({ job_id: init.body.get('file').name.replace('.wav', '') });
    if (method === 'POST' && path === '/api/v1/jobs/b/analyze')
      return jsonResponse({ job_id: 'b' }, 202);
    return undefined;
  });
  const { window, doc, sources } = await at(server);
  const files = ['a.wav', 'b.wav'].map(
    (name) => new window.File(['RIFF'], name, { type: 'audio/wav' })
  );
  const drop = new window.Event('drop', { bubbles: true, cancelable: true });
  Object.defineProperty(drop, 'dataTransfer', { value: { files } });
  doc.dispatchEvent(drop);
  await drain();
  const source = (id) => sources.filter((s) => s.url === `/api/v1/jobs/${id}/events`).at(-1);
  source('a').emit('done', JSON.stringify({ job_id: 'a' }));
  source('b').emit(
    'error',
    JSON.stringify({ code: 'ANALYSIS_FAILED', message: 'Analysis failed' })
  );
  await drain();
  assert.deepStrictEqual(
    noticeTitles(doc),
    ["1 of 2 analyzed. 1 couldn't finish."],
    "the batch's failure is in its summary only"
  );
  buttonNamed(doc, 'Try again').click();
  await drain();
  source('b').emit(
    'error',
    JSON.stringify({ code: 'ANALYSIS_FAILED', message: 'The file seems cut short' })
  );
  await drain();
  // jsdom has no layout, so every row reads as out of view.
  assert.deepStrictEqual(noticeTitles(doc), ["Couldn't finish b"]);
  const failed = library(doc).querySelector('.va-row[data-errored-id="b"]');
  assert.strictEqual(text(failed.querySelector('.va-chip')), "Couldn't finish");
  assert.strictEqual(text(failed.querySelector('.va-row__reason')), 'The file seems cut short');
  buttonNamed(doc, 'Show it').click();
  await drain(2);
  assert.strictEqual(doc.activeElement, failed.querySelector('.va-row__retry'));
  assert.deepStrictEqual(noticeTitles(doc), [], 'Show it closes the notice');
}

// Offline the installed build cannot reach its server, so the trash is disabled with the reason,
// and pressing it sends nothing.
async function offlineDelete() {
  const server = new FakeServer(FOUR);
  const { window, doc } = await at(server);
  Object.defineProperty(window.navigator, 'onLine', { value: false, configurable: true });
  window.dispatchEvent(new window.Event('offline'));
  const trash = libRow(doc, 's2').querySelector('.va-row__delete');
  assert.strictEqual(trash.disabled, true);
  assert.strictEqual(trash.title, 'Needs the server');
  trash.click();
  await drain();
  assert.strictEqual(deletePrompt(doc), null, 'no prompt');
  assert.ok(libRow(doc, 's2'), 'the row stays');
  assert.strictEqual(server.count('DELETE', '/api/v1/sessions/s2'), 0);
}

runCase(
  {
    loading,
    empty,
    'empty-on-another-host': emptyOnAnotherHost,
    sample,
    'list-error': listError,
    'rows-and-weeks': rowsAndWeeks,
    routing,
    search,
    filter,
    'shared-day-times': sharedDayTimes,
    'upload-rows': uploadRows,
    'failure-out-of-view': failureOutOfView,
    'offline-delete': offlineDelete,
  },
  process.argv[2]
);
