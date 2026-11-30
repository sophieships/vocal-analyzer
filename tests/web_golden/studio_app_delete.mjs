// jsdom cases for deleting from the Recordings page (LIBRARY.md; #347, #906), driven
// through the booted shell: a row's trash asks with the delete prompt and then deletes at once
// (the open session, an errored row, the only recording, a refused delete), while the Delete
// recording of an entry Studio cannot show still acts behind the undo bar (Undo, pagehide). A
// Practice take's delete takes its practice record and its unsaved take with it (#1275).
//
// Usage: node studio_app_delete.mjs <case>   (prints "OK" on success)

import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { erroredJob, summary } from './studio_app_fixture.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import {
  FakeServer,
  TWO,
  answerDeletePrompt,
  boot,
  deletePrompt,
  drain,
  erroredRow,
  libRow,
  openSessions,
  operationError,
  pressTrash,
  runCase,
  setHash,
  deleteRow,
  libraryOrder,
  notices,
  undoBar,
} from './studio_app_harness.mjs';

exitOnUnhandledRejection();

// A library whose s1 was saved by an older version: opened, it is the Empty state "Saved by an
// older version" whose Delete recording is the deferred delete behind the undo bar.
function olderServer() {
  const older = {
    id: 's1',
    label: null,
    filename: 's1.wav',
    timestamp: '2026-06-02T10:00:00Z',
    has_audio: false,
  };
  const server = new FakeServer({
    items: [{ ...older, headlines: {}, has_analysis: false }, TWO.items[1]],
  });
  server.handlers.push(async (method, path) =>
    method === 'GET' && path === '/api/v1/sessions/s1'
      ? jsonResponse({ ...older, result: null })
      : undefined
  );
  return server;
}
function standIn(doc) {
  return doc.querySelector('#dashboard-main .va-empty');
}
function deleteFromStandIn(doc) {
  const action = [...standIn(doc).querySelectorAll('button')].find(
    (b) => b.textContent === 'Delete recording'
  );
  assert.ok(action, 'the stand-in offers Delete recording');
  action.click();
}

// Deleting the open session from its row asks first; Delete closes the reading, drops the
// row and sends DELETE at once, and the row stays gone even when the reconciling refresh
// fails (#347, #906). No undo bar: the prompt said it can't be undone.
async function deleteOpenSession() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  await setHash(window, 'recordings/s1');
  assert.deepStrictEqual(openSessions(doc), ['s1']);

  const listsBefore = server.count('GET', '/api/v1/sessions');
  server.library = new Error('network down');
  pressTrash(doc, libRow(doc, 's1'));
  await drain();
  assert.ok(deletePrompt(doc), 'the trash asks first');
  assert.strictEqual(
    server.count('DELETE', '/api/v1/sessions/s1'),
    0,
    'nothing is sent while the prompt is open'
  );
  assert.deepStrictEqual(openSessions(doc), ['s1'], 'the reading stays open behind the prompt');
  answerDeletePrompt(doc);
  await drain();
  assert.strictEqual(
    server.count('DELETE', '/api/v1/sessions/s1'),
    1,
    'Delete sends the delete at once'
  );
  assert.deepStrictEqual(openSessions(doc), [], 'deleting the open session closes it');
  assert.strictEqual(window.location.hash, '#recordings', 'the dangling deep link is dropped');
  assert.strictEqual(undoBar(doc), null, 'no undo bar');
  assert.ok(
    server.count('GET', '/api/v1/sessions') > listsBefore,
    'the library reconciles with the server'
  );
  assert.deepStrictEqual(
    libraryOrder(doc),
    ['s2'],
    'the deleted row is gone although the refresh failed'
  );
  assert.strictEqual(
    doc.activeElement,
    libRow(doc, 's2').querySelector('.va-row__main'),
    'focus moves to the row now in its place'
  );
}

// The stand-in's Delete recording keeps the undo bar: Undo sends nothing, brings the row back
// and reopens the entry with focus on its row.
async function undoDeleteOpenSession() {
  const server = olderServer();
  const { window, doc, undoTimers } = await boot(server);
  await setHash(window, 'recordings/s1');
  assert.ok(standIn(doc), 'the entry opens as its stand-in');
  deleteFromStandIn(doc);
  await drain();
  assert.strictEqual(libRow(doc, 's1'), null);
  assert.deepStrictEqual(
    libraryOrder(doc),
    ['Undo bar', 's2'],
    "the bar stands in the row's place"
  );
  assert.strictEqual(undoBar(doc).querySelector('.va-undo__text').textContent, 'Deleted s1');
  assert.strictEqual(
    server.count('DELETE', '/api/v1/sessions/s1'),
    0,
    'nothing is sent while undo is offered'
  );

  const undo = undoBar(doc).querySelector('button');
  assert.strictEqual(undo.textContent, 'Undo');
  undo.focus();
  undo.click();
  await drain();
  assert.strictEqual(undoTimers.size, 0, 'Undo stops the timer');
  assert.strictEqual(server.count('DELETE', '/api/v1/sessions/s1'), 0, 'Undo sends nothing');
  assert.ok(libRow(doc, 's1'), 'the row is back');
  assert.strictEqual(window.location.hash, '#recordings/s1', 'the entry reopens');
  assert.ok(standIn(doc), 'as its stand-in');
  assert.strictEqual(
    doc.activeElement,
    libRow(doc, 's1').querySelector('.va-row__main'),
    'focus returns to the restored row'
  );
  assert.strictEqual(undoBar(doc), null, 'the bar closes');
}

// Leaving the page sends the pending delete at once.
async function pagehideSendsDelete() {
  const server = olderServer();
  const { window, doc } = await boot(server);
  await setHash(window, 'recordings/s1');
  deleteFromStandIn(doc);
  await drain();
  assert.strictEqual(server.count('DELETE', '/api/v1/sessions/s1'), 0);
  window.dispatchEvent(new window.Event('pagehide'));
  await drain();
  assert.strictEqual(server.count('DELETE', '/api/v1/sessions/s1'), 1, 'pagehide sends the delete');
}

// A delete the store or server refuses brings the row back, and the error notice carries the
// refusal's own message.
async function deleteFailureRestoresRow() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'DELETE' && path === '/api/v1/sessions/s1') {
      return operationError(
        500,
        'STORE_ERROR',
        'Vocal Analyzer was updated in another tab. Reload this page to continue.'
      );
    }
    return undefined;
  });
  const { doc } = await boot(server);
  deleteRow(doc, 's1');
  await drain();
  assert.strictEqual(server.count('DELETE', '/api/v1/sessions/s1'), 1);
  assert.ok(libRow(doc, 's1'), 'the row comes back');
  assert.deepStrictEqual(
    notices(doc),
    [
      [
        'error',
        "Couldn't delete s1",
        'Vocal Analyzer was updated in another tab. Reload this page to continue.',
        ['Dismiss'],
      ],
    ],
    'the failure is an error notice naming the recording'
  );
}

// An errored row's trash asks with the failed analysis's own words and deletes the job at once.
async function deleteErrored() {
  const server = new FakeServer({ items: [], errored: [erroredJob('e1')] });
  const { doc } = await boot(server);
  pressTrash(doc, erroredRow(doc, 'e1'));
  await drain();
  const prompt = deletePrompt(doc);
  assert.strictEqual(
    prompt.querySelector('.va-sheet__title').textContent,
    'Delete this recording?'
  );
  assert.strictEqual(
    prompt.querySelector('.va-sheet__body').textContent,
    "e1. Its file and its failed analysis are deleted. This can't be undone."
  );
  server.library = { items: [], errored: [] };
  answerDeletePrompt(doc);
  await drain();
  assert.strictEqual(
    server.count('DELETE', '/api/v1/sessions/e1'),
    1,
    'the errored job is deleted'
  );
  assert.strictEqual(erroredRow(doc, 'e1'), null, 'the errored row is gone');
  assert.strictEqual(undoBar(doc), null, 'no undo bar');
}

// Deleting the only recording, open beside its reading, leaves the Empty state with focus on
// its Upload action.
async function deleteOnlySession() {
  const server = new FakeServer({ items: [summary('s1', '2026-06-02T10:00:00Z')] });
  const { window, doc } = await boot(server);
  await setHash(window, 'recordings/s1');
  assert.deepStrictEqual(openSessions(doc), ['s1']);

  server.library = { items: [] };
  deleteRow(doc, 's1');
  await drain();
  assert.strictEqual(server.count('DELETE', '/api/v1/sessions/s1'), 1);
  assert.deepStrictEqual(libraryOrder(doc), [], 'no row is left');
  assert.deepStrictEqual(openSessions(doc), []);
  const empty = doc.querySelector('#studio-library .va-empty');
  assert.ok(empty, 'the Empty state shows');
  assert.strictEqual(empty.querySelector('h2').textContent, 'No recordings yet');
  assert.strictEqual(
    doc.activeElement,
    empty.querySelector('button'),
    'focus moves to Add recording'
  );
  assert.strictEqual(doc.activeElement.textContent, 'Add recording');
}

// A practice record the installed app's /practice-records answers, linked to `sessionId`.
function practiceRecord(id, sessionId) {
  return {
    id,
    timestamp: '2026-06-02T10:00:00Z',
    duration_seconds: 60,
    percent_in_target: 50,
    exercise: null,
    exercise_id: null,
    exercise_adherence: null,
    dispersion_estimator: null,
    median_pitch_hz: 200,
    median_dispersion_hz: null,
    target_low: null,
    target_high: null,
    session_id: sessionId,
    self_rating: null,
    feedback_mode: null,
    stage_kind: null,
    plan_id: null,
  };
}

// A server whose s1 is the Practice take of record r1; deleting r1 drops it from the list.
function practiceServer() {
  const server = new FakeServer(TWO);
  let records = [practiceRecord('r1', 's1')];
  server.handlers.push(async (method, path) => {
    if (method === 'GET' && path === '/api/v1/practice-records')
      return jsonResponse({ items: records, deleted_ids: [] });
    if (method === 'DELETE' && path === '/api/v1/practice-records/r1') {
      records = [];
      return new Response(null, { status: 204 });
    }
    return undefined;
  });
  return server;
}

// The page's take log (practice-take-log.ts) as raw IndexedDB rows: a take row and one chunk per id.
function takeLog(window) {
  return new Promise((resolve, reject) => {
    const opening = window.indexedDB.open('vocal-analyzer-takes', 2);
    opening.onupgradeneeded = () => {
      for (const name of ['takes', 'chunks']) {
        if (!opening.result.objectStoreNames.contains(name)) opening.result.createObjectStore(name);
      }
    };
    opening.onsuccess = () => resolve(opening.result);
    opening.onerror = () => reject(opening.error);
  });
}
function done(tx) {
  return new Promise((resolve, reject) => {
    tx.oncomplete = resolve;
    tx.onerror = () => reject(tx.error);
  });
}
async function seedTakes(window, ids) {
  const db = await takeLog(window);
  const tx = db.transaction(['takes', 'chunks'], 'readwrite');
  for (const id of ids) {
    tx.objectStore('takes').put({ owner: 'practice', id }, id);
    tx.objectStore('chunks').put(new ArrayBuffer(4), [id, 0]);
  }
  await done(tx);
  db.close();
}
async function loggedTakes(window) {
  const db = await takeLog(window);
  const tx = db.transaction(['takes', 'chunks'], 'readonly');
  const keys = (name) =>
    new Promise((resolve) => {
      tx.objectStore(name).getAllKeys().onsuccess = (e) => resolve(e.target.result);
    });
  const [takes, chunks] = [await keys('takes'), await keys('chunks')];
  db.close();
  return { takes: [...takes], chunks: chunks.map((key) => key[0]) };
}

// A Practice take's trash says its practice record goes too; Delete removes the record before
// the analysis, and the record's take-log rows with it. Another take's rows stay.
async function deletePracticeTake() {
  const server = practiceServer();
  const { window, doc } = await boot(server);
  await seedTakes(window, ['r1', 'r9']);
  pressTrash(doc, libRow(doc, 's1'));
  await drain();
  assert.match(
    deletePrompt(doc).querySelector('.va-sheet__body').textContent,
    /\. Its audio and its reading are deleted\. Its practice record goes too\. This can't be undone\.$/
  );
  answerDeletePrompt(doc);
  await drain();
  const deletes = server.calls.filter((c) => c.method === 'DELETE').map((c) => c.path);
  assert.deepStrictEqual(
    deletes,
    ['/api/v1/practice-records/r1', '/api/v1/sessions/s1'],
    'the record goes first, then its analysis'
  );
  assert.deepStrictEqual(
    await loggedTakes(window),
    { takes: ['r9'], chunks: ['r9'] },
    "the record's unsaved take is gone"
  );
  assert.deepStrictEqual(libraryOrder(doc), ['s2']);
  assert.deepStrictEqual(notices(doc), []);
}

// A recording Practice did not save asks without the record sentence and deletes only itself.
async function deleteRecordingWithoutRecord() {
  const server = practiceServer();
  const { doc } = await boot(server);
  pressTrash(doc, libRow(doc, 's2'));
  await drain();
  assert.doesNotMatch(
    deletePrompt(doc).querySelector('.va-sheet__body').textContent,
    /practice record/
  );
  answerDeletePrompt(doc);
  await drain();
  assert.deepStrictEqual(
    server.calls.filter((c) => c.method === 'DELETE').map((c) => c.path),
    ['/api/v1/sessions/s2']
  );
  assert.deepStrictEqual(libraryOrder(doc), ['s1']);
}

// The deferred delete of a Practice take Studio cannot show takes its record too, once the
// undo bar ends.
async function deferredDeletePracticeTake() {
  const server = olderServer();
  server.handlers.unshift(async (method, path) => {
    if (method === 'GET' && path === '/api/v1/practice-records')
      return jsonResponse({ items: [practiceRecord('r1', 's1')], deleted_ids: [] });
    if (method === 'DELETE' && path === '/api/v1/practice-records/r1')
      return new Response(null, { status: 204 });
    return undefined;
  });
  const { window, doc, expireUndo } = await boot(server);
  await setHash(window, 'recordings/s1');
  deleteFromStandIn(doc);
  await drain();
  assert.strictEqual(
    server.calls.filter((c) => c.method === 'DELETE').length,
    0,
    'nothing is sent while undo is offered'
  );
  await expireUndo();
  assert.deepStrictEqual(
    server.calls.filter((c) => c.method === 'DELETE').map((c) => c.path),
    ['/api/v1/practice-records/r1', '/api/v1/sessions/s1']
  );
}

// A library refresh that answers while a confirmed delete is still in flight leaves the row
// gone, and on a wide page the reading that replaces the closed one is never the recording
// being deleted.
async function refreshDuringDelete(wide) {
  const server = new FakeServer(TWO);
  let release;
  const held = new Promise((r) => {
    release = r;
  });
  server.handlers.push(async (method, path) => {
    if (method === 'DELETE' && path === '/api/v1/sessions/s1') await held;
    return undefined;
  });
  const { window, doc } = await boot(server, {}, 'recordings', { wide });
  // A wide page opens the latest recording beside the list; the delete closes it.
  const opened = [];
  const watch = () => opened.push(openSessions(doc));
  deleteRow(doc, 's1');
  await drain();
  watch();
  assert.strictEqual(server.count('DELETE', '/api/v1/sessions/s1'), 1, 'the delete is sent');
  const listsBefore = server.count('GET', '/api/v1/sessions');
  await setHash(window, 'progress');
  await setHash(window, 'recordings');
  watch();
  assert.ok(
    server.count('GET', '/api/v1/sessions') > listsBefore,
    'returning to Recordings refreshes the list'
  );
  assert.ok(!libraryOrder(doc).includes('s1'), 'the row stays gone while its delete is held');
  release();
  await drain();
  watch();
  assert.ok(!libraryOrder(doc).includes('s1'), 'the row stays gone after the delete answers');
  if (wide)
    assert.ok(
      opened.every((open) => open[0] !== 's1'),
      'the recording being deleted never opens'
    );
}

const CASES = {
  'delete-open-session': deleteOpenSession,
  'delete-errored': deleteErrored,
  'delete-only-session': deleteOnlySession,
  'undo-delete-open-session': undoDeleteOpenSession,
  'pagehide-sends-delete': pagehideSendsDelete,
  'delete-failure-restores-row': deleteFailureRestoresRow,
  'delete-practice-take': deletePracticeTake,
  'delete-recording-without-record': deleteRecordingWithoutRecord,
  'deferred-delete-practice-take': deferredDeletePracticeTake,
  'refresh-during-delete': () => refreshDuringDelete(false),
  'refresh-during-delete-wide': () => refreshDuringDelete(true),
};

runCase(CASES, process.argv[2]);
