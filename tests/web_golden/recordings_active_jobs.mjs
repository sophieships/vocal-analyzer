import assert from 'node:assert/strict';
import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import { summary } from './studio_app_fixture.mjs';
import {
  boot,
  drain,
  FakeServer,
  libraryOrder,
  openSessions,
  operationError,
  runCase,
  TWO,
} from './studio_app_harness.mjs';

exitOnUnhandledRejection();

async function activeAtBoot(direct) {
  const server = new FakeServer({ items: [] });
  let release;
  const listed = new Promise((resolve) => {
    release = resolve;
  });
  let active = true;
  server.handlers.push(async (method, path) => {
    if (method !== 'GET' || path !== '/api/v1/jobs') return undefined;
    await listed;
    return jsonResponse({
      items: active
        ? [
            {
              id: 'pending-take',
              name: 'Free practice',
              phase: 'transcribing',
              fraction: 0.35,
              session_id: 'pending-take',
            },
          ]
        : [],
    });
  });
  const { window, doc, sources } = await boot(
    server,
    {},
    direct ? 'recordings/pending-take' : 'recordings'
  );
  assert.equal(server.count('GET', '/api/v1/sessions/pending-take'), 0);
  release();
  await drain();
  assert.equal(sources.length, 1);
  assert.equal(sources[0].url, '/api/v1/jobs/pending-take/events');
  sources[0].emit(
    'snapshot',
    JSON.stringify({
      phase: 'transcribing',
      fraction: 0.35,
      message: 'Transcribing with Whisper...',
      filename: 'realtime-session.wav',
    })
  );
  await drain();
  const row = doc.querySelector('#studio-library [data-job-id="pending-take"]');
  assert.equal(row.querySelector('.va-row__name').textContent, 'Free practice');
  assert.equal(row.querySelector('.va-row__caption').textContent, 'Transcribing with Whisper...');
  assert.equal(row.querySelector('.va-row__pct').textContent, '35%');
  if (!direct) {
    row.querySelector('.va-row__main').click();
    await drain();
  }
  assert.equal(window.location.hash, '#recordings/pending-take');
  const panel = doc.querySelector('.va-pending');
  assert.equal(panel.querySelector('.va-notice__title').textContent, 'Analyzing Free practice');
  assert.equal(panel.querySelector('.va-notice__caption').textContent, 'Transcribing, step 2 of 4');
  assert.equal(panel.querySelector('.va-notice__bar').getAttribute('aria-valuenow'), '35');
  assert.equal(row.querySelector('.va-row__main').getAttribute('aria-current'), 'page');
  assert.equal(server.count('GET', '/api/v1/sessions/pending-take'), 0);
  active = false;
  server.library.items = [summary('pending-take', '2026-11-05T12:00:00Z')];
  sources[0].emit('done', '{"job_id":"pending-take"}');
  await drain();
  assert.equal(doc.querySelector('.va-pending'), null);
  assert.equal(server.count('GET', '/api/v1/sessions/pending-take'), 1);
  assert.ok(doc.querySelector('#studio-library [data-session-id="pending-take"]'));
  window.close();
}

// A recording opens while the library is still loading, and when the active analyses do not load
// the library and the recording still do.
async function unlisted() {
  const server = new FakeServer(TWO);
  let release;
  const listed = new Promise((resolve) => {
    release = resolve;
  });
  server.handlers.push(async (method, path) => {
    if (method !== 'GET') return undefined;
    if (path === '/api/v1/jobs') return operationError(503, 'SERVICE_UNAVAILABLE', 'Busy');
    if (path === '/api/v1/sessions') await listed;
    return undefined;
  });
  const { window, doc } = await boot(server, {}, 'recordings/s1');
  assert.equal(server.count('GET', '/api/v1/sessions/s1'), 1);
  assert.equal(doc.getElementById('reading-name').textContent, 's1');
  release();
  await drain();
  assert.deepEqual(libraryOrder(doc), ['s1', 's2']);
  assert.deepEqual(openSessions(doc), ['s1']);
  window.close();
}

runCase(
  { list: () => activeAtBoot(false), panel: () => activeAtBoot(true), unlisted },
  process.argv[2]
);
