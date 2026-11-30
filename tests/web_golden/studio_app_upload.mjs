// jsdom cases for uploading files in Studio and the queue that follows each job, driven through
// the booted shell (studio_app_harness.mjs) against a controllable fetch.
//
// Usage: node studio_app_upload.mjs <case>   (prints "OK" on success)

import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import {
  FakeServer,
  TWO,
  boot,
  drain,
  erroredRow,
  notices,
  openSessions,
  runCase,
  setHash,
  showsError,
} from './studio_app_harness.mjs';
import { sessionPayload } from './studio_app_fixture.mjs';

exitOnUnhandledRejection();

function dropFiles(window, names) {
  const files = names.map((name) => new window.File(['RIFF'], name, { type: 'audio/wav' }));
  const event = new window.Event('drop', { bubbles: true, cancelable: true });
  Object.defineProperty(event, 'dataTransfer', { value: { files } });
  window.document.dispatchEvent(event);
}

function jobRowNames(doc) {
  return [...doc.querySelectorAll('#studio-library .va-row[data-job-id]')].map(
    (row) => row.querySelector('.va-row__name').textContent
  );
}

function libraryNotice(doc) {
  return doc.querySelector('#studio-library .va-library__notices .va-notice');
}

// Several files dropped on Studio, or chosen in its picker, start one analysis
// each: every file is a row in the library and no report opens. When the last
// one finishes, the library sums the batch up in a Notice and its Try again runs
// the failed file again. One dropped file still opens its report.
async function uploadSeveralFiles() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path, init) => {
    if (method === 'POST' && path === '/api/v1/jobs') {
      return jsonResponse({ job_id: init.body.get('file').name.replace('.wav', '') });
    }
    if (method === 'POST' && path === '/api/v1/jobs/b/analyze')
      return jsonResponse({ job_id: 'b' });
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  assert.ok(doc.getElementById('file-input').multiple, 'the picker accepts several files');

  dropFiles(window, ['a.wav', 'b.wav', 'c.wav']);
  await drain();
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 3);
  assert.deepStrictEqual(jobRowNames(doc), ['a', 'b', 'c']);
  assert.deepStrictEqual(
    sources.map((s) => s.url),
    ['/api/v1/jobs/a/events', '/api/v1/jobs/b/events', '/api/v1/jobs/c/events']
  );
  assert.strictEqual(window.location.hash, '#recordings', 'no report opens for a batch');

  sources[0].emit('done', JSON.stringify({ job_id: 'a' }));
  sources[1].emit(
    'error',
    JSON.stringify({ code: 'job_not_complete', message: 'Analysis failed' })
  );
  await drain();
  assert.strictEqual(libraryNotice(doc), null, 'no summary while a file is still analyzing');
  sources[2].emit('done', JSON.stringify({ job_id: 'c' }));
  await drain();
  assert.strictEqual(
    server.count('GET', '/api/v1/jobs/a') + server.count('GET', '/api/v1/jobs/c'),
    0,
    "a batch's finished files do not open"
  );
  assert.deepStrictEqual(jobRowNames(doc), []);
  assert.ok(erroredRow(doc, 'b'), 'the failed file is a row');
  const notice = libraryNotice(doc);
  assert.strictEqual(
    notice.querySelector('.va-notice__title').textContent,
    "2 of 3 analyzed. 1 couldn't finish."
  );
  const actions = [...notice.querySelectorAll('.va-notice__actions button')];
  assert.deepStrictEqual(
    actions.map((b) => b.textContent),
    ['Try again', 'Dismiss']
  );

  actions[0].click();
  await drain();
  assert.strictEqual(
    server.count('POST', '/api/v1/jobs/b/analyze'),
    1,
    'Try again runs the failed file again'
  );
  assert.strictEqual(libraryNotice(doc), null, 'Try again dismisses the summary');
  assert.deepStrictEqual(jobRowNames(doc), ['b']);
  assert.strictEqual(sources.at(-1).url, '/api/v1/jobs/b/events');

  const input = doc.getElementById('file-input');
  const picked = ['d.wav', 'e.wav'].map(
    (name) => new window.File(['RIFF'], name, { type: 'audio/wav' })
  );
  Object.defineProperty(input, 'files', { value: picked, configurable: true });
  input.dispatchEvent(new window.Event('change', { bubbles: true }));
  await drain();
  assert.deepStrictEqual(jobRowNames(doc), ['b', 'd', 'e'], 'picked files are rows too');

  dropFiles(window, ['solo.wav']);
  await drain();
  assert.deepStrictEqual(jobRowNames(doc), ['b', 'd', 'e'], 'one file is not a library row');
  assert.strictEqual(sources.at(-1).url, '/api/v1/jobs/solo/events');
  sources.at(-1).emit('done', JSON.stringify({ job_id: 'solo' }));
  await drain();
  assert.strictEqual(server.count('GET', '/api/v1/sessions/solo'), 1, 'one file opens its report');
  assert.strictEqual(window.location.hash, '#recordings/solo', 'at its own address');
  assert.strictEqual(doc.getElementById('reading-name').textContent, 'solo');
}

// Answers POST /jobs with job-1, job-2, … in the order the uploads arrive.
function numberedJobs(server) {
  let jobs = 0;
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs')
      return jsonResponse({ job_id: `job-${++jobs}` });
    return undefined;
  });
}

function summaryTitle(doc) {
  return libraryNotice(doc)?.querySelector('.va-notice__title').textContent ?? null;
}

// Dropping several files on Studio while a reading is open uploads them as rows
// and leaves the reading open at its own address (#1405, hazard 14).
async function uploadKeepsOpenReading() {
  const server = new FakeServer(TWO);
  numberedJobs(server);
  const { window, doc } = await boot(server, {}, 'recordings/s1');
  await drain();
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  const entries = window.history.length;

  dropFiles(window, ['a.wav', 'b.wav']);
  await drain();
  assert.strictEqual(server.count('POST', '/api/v1/jobs'), 2);
  assert.deepStrictEqual(jobRowNames(doc), ['a', 'b']);
  assert.strictEqual(window.location.hash, '#recordings/s1', "the reading's address stays");
  assert.strictEqual(window.history.length, entries, 'with no history entry added');
  assert.deepStrictEqual(openSessions(doc), ['s1'], 'the reading stays on screen');
}

// Two files with the same name and size are two uploads: two rows while they
// upload and after the server answers, and a summary counting both (#1405, hazard 16).
async function sameNameFilesKeepTheirOwnRows() {
  const server = new FakeServer(TWO);
  const answers = [];
  let jobs = 0;
  server.handlers.push((method, path) => {
    if (method !== 'POST' || path !== '/api/v1/jobs') return undefined;
    return new Promise((resolve) => {
      answers.push(() => resolve(jsonResponse({ job_id: `job-${++jobs}` })));
    });
  });
  const { window, doc, sources } = await boot(server);

  dropFiles(window, ['take.wav', 'take.wav']);
  await drain();
  assert.strictEqual(answers.length, 2, 'both files are uploading');
  assert.deepStrictEqual(
    jobRowNames(doc),
    ['take', 'take'],
    'one row per upload while they upload'
  );
  answers[0]();
  await drain();
  assert.deepStrictEqual(
    jobRowNames(doc),
    ['take', 'take'],
    'the second upload keeps its row when the first answers'
  );
  answers[1]();
  await drain();
  assert.deepStrictEqual(
    sources.map((s) => s.url),
    ['/api/v1/jobs/job-1/events', '/api/v1/jobs/job-2/events']
  );

  sources[0].emit('done', JSON.stringify({ job_id: 'job-1' }));
  await drain();
  assert.strictEqual(summaryTitle(doc), null, 'no summary while the second file analyzes');
  sources[1].emit('done', JSON.stringify({ job_id: 'job-2' }));
  await drain();
  assert.strictEqual(summaryTitle(doc), '2 of 2 analyzed.');
}

// Files added while a batch runs join it: one summary counts all of them (#1405, hazard 17).
async function secondBatchJoinsRunningOne() {
  const server = new FakeServer(TWO);
  numberedJobs(server);
  const { window, doc, sources } = await boot(server);

  dropFiles(window, ['a.wav', 'b.wav', 'c.wav']);
  await drain();
  sources[0].emit('done', JSON.stringify({ job_id: 'job-1' }));
  await drain();
  dropFiles(window, ['d.wav', 'e.wav']);
  await drain();
  assert.deepStrictEqual(jobRowNames(doc), ['b', 'c', 'd', 'e']);
  assert.strictEqual(sources.length, 5);

  for (const n of [2, 3, 4]) sources[n - 1].emit('done', JSON.stringify({ job_id: `job-${n}` }));
  await drain();
  assert.strictEqual(summaryTitle(doc), null, 'no summary while a file of either drop analyzes');
  sources[4].emit(
    'error',
    JSON.stringify({ code: 'job_not_complete', message: 'Analysis failed' })
  );
  await drain();
  assert.strictEqual(summaryTitle(doc), "4 of 5 analyzed. 1 couldn't finish.");
}

// One file's upload whose event stream runs out of reconnects while the analyzer finishes:
// the page asks the job's status once and opens the finished recording (#1406).
async function lostStreamOpensFinishedUpload() {
  const server = new FakeServer(TWO);
  let answer = () => {};
  const status = new Promise((resolve) => {
    answer = resolve;
  });
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs') return jsonResponse({ job_id: 'up1' });
    if (method === 'GET' && path === '/api/v1/jobs/up1') return status;
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  dropFiles(window, ['take.wav']);
  await drain();
  assert.strictEqual(sources.at(-1).url, '/api/v1/jobs/up1/events');
  // The adapter's default allows ten reconnects; the eleventh drop loses the stream.
  for (let drop = 0; drop < 11; drop += 1) sources.at(-1).emit('error', undefined);
  await drain();
  assert.strictEqual(
    server.count('GET', '/api/v1/jobs/up1'),
    1,
    "the page asks the job's status once"
  );
  assert.deepStrictEqual(
    notices(doc),
    [['progress', 'Analyzing take', 'Connection interrupted. Reconnecting…', []]],
    'the notice says so while the status check runs'
  );
  answer(jsonResponse({ id: 'up1', status: 'done', filename: 'take.wav' }));
  await drain();
  assert.ok(!showsError(doc), `no failure notice: ${JSON.stringify(notices(doc))}`);
  assert.strictEqual(window.location.hash, '#recordings/up1', 'the finished recording opens');
  assert.strictEqual(server.count('GET', '/api/v1/sessions/up1'), 1);
}

function rowNames(doc) {
  return [...doc.querySelectorAll('#studio-library .va-row .va-row__name')].map(
    (name) => name.textContent
  );
}

// A re-analysis of s1 keeps s1's one row in the library: its job draws no row of its own (#1406).
async function reanalysisDrawsNoSecondRow() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/sessions/s1/jobs')
      return jsonResponse({ job_id: 'n1' });
    if (method === 'GET' && path === '/api/v1/sessions/s1')
      return jsonResponse({ ...sessionPayload('s1'), has_audio: true });
    if (method === 'HEAD' && path === '/api/v1/sessions/s1/audio')
      return new Response(null, { status: 200 });
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  await setHash(window, 'recordings/s1');
  doc.getElementById('reanalyze-btn').click();
  await drain();
  assert.strictEqual(sources.at(-1).url, '/api/v1/jobs/n1/events', 'the re-analysis runs');
  sources.at(-1).emit(
    'progress',
    JSON.stringify({
      phase: 'analyzing',
      fraction: 0.4,
      message: 'Measuring pitch',
      filename: 's1.wav',
    })
  );
  await drain();
  assert.deepStrictEqual(jobRowNames(doc), [], 'no job row');
  assert.deepStrictEqual(
    rowNames(doc).filter((name) => name === 's1'),
    ['s1'],
    's1 is listed once'
  );
}

// The queue reads each job's stream: a keepalive frame changes nothing, progress shows the
// analyzer's words, and a terminal error's message is the failed row's reason.
async function queueReadsTheStream() {
  const server = new FakeServer(TWO);
  numberedJobs(server);
  const { window, doc, sources } = await boot(server);
  dropFiles(window, ['a.wav', 'b.wav']);
  await drain();
  sources[0].emit(
    'progress',
    JSON.stringify({
      phase: 'analyzing',
      fraction: 0.5,
      message: 'Measuring resonance',
      filename: 'a.wav',
    })
  );
  sources[0].emit('progress', ': keepalive');
  await drain();
  assert.strictEqual(sources[0].closed, false, 'a keepalive keeps the stream');
  const row = doc.querySelector('#studio-library .va-row[data-job-id="job-1"]');
  assert.strictEqual(row.querySelector('.va-row__status').textContent, 'Measuring resonance');
  sources[0].emit(
    'error',
    JSON.stringify({ code: 'TRANSCRIPTION_FAILED', message: 'Transcription failed' })
  );
  await drain();
  assert.strictEqual(sources[0].closed, true, 'a terminal error closes the stream');
  assert.strictEqual(
    erroredRow(doc, 'job-1').querySelector('.va-row__reason').textContent,
    'Transcription failed'
  );
}

const CASES = {
  'upload-several-files': uploadSeveralFiles,
  'upload-keeps-open-reading': uploadKeepsOpenReading,
  'same-name-files-keep-their-own-rows': sameNameFilesKeepTheirOwnRows,
  'second-batch-joins-running-one': secondBatchJoinsRunningOne,
  'lost-stream-opens-finished-upload': lostStreamOpensFinishedUpload,
  'reanalysis-draws-no-second-row': reanalysisDrawsNoSecondRow,
  'queue-reads-the-stream': queueReadsTheStream,
};

runCase(CASES, process.argv[2]);
