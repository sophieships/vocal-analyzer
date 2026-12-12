// The browser asks before uploads, reruns and edits. Reading and Compare work without a download.
//
// Usage: node studio_runtime_consent.mjs <case>   (prints "OK" on success)

import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import {
  absentRuntime,
  consentButton,
  downloadNotices,
  readConsent,
} from './runtime_consent_fixture.mjs';
import { RESULT, sessionPayload } from './studio_app_fixture.mjs';
import {
  FakeServer,
  TWO,
  boot,
  chooseFile,
  drain,
  hidden,
  libRow,
  notices,
  openSessions,
  runCase,
  setHash,
} from './studio_app_harness.mjs';

exitOnUnhandledRejection();

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const compareLogic = require(resolve(HERE, '..', '..', 'web/app/studio/compare-logic.ts'));

// With the runtime not installed, an upload and a re-run open the consent sheet before they
// download it. Not now changes nothing: the open report stays open and no job starts. After
// Download and continue the download's notice stands at the top, and once it finishes the
// upload replaces the open report.
async function runtimeDownloadAsksFirst() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs') return jsonResponse({ job_id: 'up1' });
    if (method === 'GET' && path === '/api/v1/sessions/s1')
      return jsonResponse({ ...sessionPayload('s1'), has_audio: true });
    // Re-analyze waits for the recording's audio.
    if (method === 'HEAD' && path === '/api/v1/sessions/s1/audio')
      return new Response(null, { status: 200 });
    return undefined;
  });
  const { window, doc } = await boot(server);
  // The report opens before the runtime is missing: opening one asks too (reportAsksBeforeRuntimeDownload).
  await setHash(window, 'recordings/s1');
  const runtime = absentRuntime();
  window.vaTestModules.installDevice(runtime.device);
  const slot = doc.getElementById('studio-notices');
  const answer = async (label) => {
    consentButton(doc, label).click();
    await drain();
  };

  doc.getElementById('reanalyze-btn').click();
  await drain();
  assert.strictEqual(
    readConsent(doc).title,
    'Download the analyzer to this browser?',
    'a re-run asks first'
  );
  await answer('Not now');
  assert.strictEqual(
    server.count('POST', '/api/v1/sessions/s1/jobs'),
    0,
    'a declined re-run starts no job'
  );

  chooseFile(window, doc.getElementById('file-input'), 'take.wav');
  await drain();
  assert.deepStrictEqual(
    readConsent(doc).buttons,
    ['Download and continue', 'Not now'],
    'an upload asks first'
  );
  assert.strictEqual(
    window.location.hash,
    '#recordings/s1',
    'the open report stays open while Studio asks'
  );
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  await answer('Not now');
  assert.strictEqual(readConsent(doc), null);
  assert.strictEqual(
    window.location.hash,
    '#recordings/s1',
    'a declined upload keeps the open report'
  );
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 0, 'a declined upload saves nothing');

  chooseFile(window, doc.getElementById('file-input'), 'take.wav');
  await drain();
  await answer('Download and continue');
  assert.deepStrictEqual(
    downloadNotices(slot),
    [['progress', 'Downloading the analyzer', '0 of 22 MB', []]],
    "the sheet becomes the download's notice at the top"
  );
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 0, 'the upload waits for the download');
  runtime.downloads[0].finish();
  await drain();
  assert.deepStrictEqual(downloadNotices(slot), []);
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 1, 'the agreed upload is saved');
  assert.strictEqual(window.location.hash, '#recordings', 'the upload replaces the open report');
}

async function readingAndCompareOffline() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  const runtime = absentRuntime();
  window.vaTestModules.installDevice(runtime.device);
  libRow(doc, 's1').querySelector('.va-row__main').click();
  await drain();
  assert.strictEqual(server.count('GET', '/api/v1/sessions/s1'), 1);
  assert.strictEqual(readConsent(doc), null);
  await setHash(window, compareLogic.compareArg('s1', 's2'));
  assert.strictEqual(server.count('GET', '/api/v1/sessions/s2'), 1);
  assert.ok(doc.getElementById('studio-compare'));
  assert.strictEqual(readConsent(doc), null);
  assert.strictEqual(runtime.downloads.length, 0);
}

// The browser build times edited words with the runtime, so the first click on a row's words asks
// for its download. Not now leaves the words as they were; after Download and continue the
// download's notice stands with the reading's notices, and once it finishes the row opens.
async function wordsAskBeforeRuntimeDownload() {
  const words = [
    { text: 'Hi', start: 0.5, end: 0.9 },
    { text: 'there', start: 1.0, end: 1.4 },
  ];
  const result = {
    ...RESULT,
    transcript: { full_text: 'Hi there', model_name: 'small', vowel_formants: [], segments: words },
  };
  const stored = {
    schema: 1,
    edited_at: '2026-11-01T10:00:00+00:00',
    consumed_by: null,
    whisper_words: words,
    words: [
      { ...words[0], text: 'Hello', changed: true },
      { ...words[1], changed: false },
    ],
  };
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'GET' && path === '/api/v1/sessions/s1')
      return jsonResponse({ ...sessionPayload('s1'), result });
    if (method === 'PUT' && path === '/api/v1/sessions/s1/transcript') return jsonResponse(stored);
    return undefined;
  });
  const { window, doc } = await boot(server);
  await setHash(window, 'recordings/s1');
  const runtime = absentRuntime();
  window.vaTestModules.installDevice(runtime.device);
  const slot = doc.getElementById('studio-notices');
  const rowWords = () => doc.querySelector('#transcript-card .va-trow__words');
  const input = () => doc.querySelector('#transcript-card .va-trow__input');

  rowWords().click();
  await drain();
  assert.strictEqual(
    readConsent(doc).title,
    'Download the analyzer to this browser?',
    'a click on the words asks for the download first'
  );
  consentButton(doc, 'Not now').click();
  await drain();
  assert.strictEqual(readConsent(doc), null);
  assert.strictEqual(input(), null, 'Not now leaves the words as they were');

  rowWords().click();
  await drain();
  consentButton(doc, 'Download and continue').click();
  await drain();
  assert.deepStrictEqual(
    downloadNotices(slot),
    [['progress', 'Downloading the analyzer', '0 of 22 MB', []]],
    "the download's notice stands with the reading's notices"
  );
  assert.strictEqual(input(), null, 'the row waits for the download');
  runtime.downloads[0].finish();
  await drain();
  assert.deepStrictEqual(downloadNotices(slot), []);
  assert.strictEqual(input().value, 'Hi there', 'the row opens once the download finishes');
  input().value = 'Hello there';
  input().dispatchEvent(
    new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
  );
  await drain();
  assert.deepStrictEqual(
    server
      .bodies('PUT', '/api/v1/sessions/s1/transcript')
      .map((body) => body.words.map((word) => word.text)),
    [['Hello', 'there']]
  );
}

// Re-analyze settles the reading's words before it asks for the download. Not now runs nothing,
// so the words are editable again.
async function reanalyzeDeclinedLeavesWordsEditable() {
  const words = [
    { text: 'Hi', start: 0.5, end: 0.9 },
    { text: 'there', start: 1.0, end: 1.4 },
  ];
  const result = {
    ...RESULT,
    transcript: { full_text: 'Hi there', model_name: 'small', vowel_formants: [], segments: words },
  };
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'GET' && path === '/api/v1/sessions/s1')
      return jsonResponse({ ...sessionPayload('s1'), has_audio: true, result });
    if (method === 'HEAD' && path === '/api/v1/sessions/s1/audio')
      return new Response(null, { status: 200 });
    return undefined;
  });
  const { window, doc } = await boot(server);
  await setHash(window, 'recordings/s1');
  const runtime = absentRuntime();
  window.vaTestModules.installDevice(runtime.device);
  const rowWords = () => doc.querySelector('#transcript-card .va-trow__words');

  assert.strictEqual(rowWords().getAttribute('tabindex'), '0', 'the words take the caret');
  doc.getElementById('reanalyze-btn').click();
  await drain();
  assert.strictEqual(
    readConsent(doc).title,
    'Download the analyzer to this browser?',
    'a re-run asks first'
  );
  consentButton(doc, 'Not now').click();
  await drain();
  assert.strictEqual(
    server.count('POST', '/api/v1/sessions/s1/jobs'),
    0,
    'a declined re-run starts no job'
  );
  assert.strictEqual(rowWords().getAttribute('tabindex'), '0', 'the words are editable again');
  assert.notEqual(
    doc.getElementById('reanalyze-btn').getAttribute('aria-disabled'),
    'true',
    'Re-analyze can be pressed again'
  );
}

// Removing the runtime in Settings takes the agreement with it: the next upload asks again.
async function asksAgainAfterRuntimeRemoved() {
  let uploads = 0;
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs')
      return jsonResponse({ job_id: `up${++uploads}` });
    return undefined;
  });
  const { window, doc } = await boot(server);
  const runtime = absentRuntime();
  window.vaTestModules.installDevice(runtime.device);

  chooseFile(window, doc.getElementById('file-input'), 'first.wav');
  await drain();
  consentButton(doc, 'Download and continue').click();
  await drain();
  runtime.downloads[0].finish();
  await drain();
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 1, 'the agreed upload is saved');

  chooseFile(window, doc.getElementById('file-input'), 'second.wav');
  await drain();
  assert.strictEqual(
    readConsent(doc),
    null,
    'with the runtime installed the next upload asks nothing'
  );
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 2);

  runtime.remove();
  chooseFile(window, doc.getElementById('file-input'), 'third.wav');
  await drain();
  assert.strictEqual(
    readConsent(doc)?.title,
    'Download the analyzer to this browser?',
    'after a removal the upload asks again'
  );
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 2, 'the upload waits for the answer');
  consentButton(doc, 'Not now').click();
  await drain();
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 2, 'a declined upload saves nothing');
  assert.strictEqual(runtime.downloads.length, 1, 'nothing downloads without an answer');
}

const CASES = {
  'runtime-download-asks-first': runtimeDownloadAsksFirst,
  'reading-and-compare-offline': readingAndCompareOffline,
  'words-ask-before-runtime-download': wordsAskBeforeRuntimeDownload,
  'reanalyze-declined-leaves-words-editable': reanalyzeDeclinedLeavesWordsEditable,
  'asks-again-after-runtime-removed': asksAgainAfterRuntimeRemoved,
};

runCase(CASES, process.argv[2]);
