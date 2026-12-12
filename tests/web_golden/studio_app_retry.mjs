// jsdom cases for retrying a failed analysis from the Recordings list: Retry
// POSTs the analyze go-signal once, the re-queued job is watched to its failure
// or its saved session, benign conflicts drop the row, and a refusal keeps it.
//
// Usage: node studio_app_retry.mjs <case>   (prints "OK" on success)

import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import { erroredJob, summary } from './studio_app_fixture.mjs';
import {
  FakeServer,
  boot,
  drain,
  erroredRow,
  libRow,
  notices,
  operationError,
  runCase,
  showsError,
} from './studio_app_harness.mjs';

exitOnUnhandledRejection();

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, '..', '..');
const { authErrorMessage } = require(resolve(REPO_ROOT, 'web/app/shared/auth-fetch.ts'));

// Retry POSTs the analyze go-signal once (a double-click while the request is
// outstanding is ignored), drops the row, and watches the re-queued job. The
// library refreshes when the job fails again, so the take returns as a failed row.
async function retryThenFailAgain() {
  const server = new FakeServer({ items: [], errored: [erroredJob('e1')] });
  let openPost;
  const postGate = new Promise((r) => {
    openPost = r;
  });
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs/e1/analyze') {
      await postGate;
      return jsonResponse({ job_id: 'e1' }, 202);
    }
    return undefined;
  });
  const { doc, sources } = await boot(server);

  const retry = erroredRow(doc, 'e1').querySelector('.va-row__retry');
  retry.focus();
  retry.click();
  await drain();
  assert.equal(doc.activeElement, retry);
  assert.equal(retry.getAttribute('aria-disabled'), 'true', 'Retry disables while in flight');
  assert.equal(
    erroredRow(doc, 'e1').querySelector('.va-row__end').getAttribute('aria-disabled'),
    'true',
    'Delete disables while Retry is in flight'
  );
  erroredRow(doc, 'e1')
    .querySelector('.va-row__retry')
    .dispatchEvent(new doc.defaultView.Event('click'));
  await drain();
  openPost();
  await drain();
  assert.strictEqual(
    server.count('POST', '/api/v1/jobs/e1/analyze'),
    1,
    'a double-click sends one POST'
  );
  assert.strictEqual(erroredRow(doc, 'e1'), null, 'a successful retry drops the errored row');
  assert.deepStrictEqual(
    notices(doc),
    [['progress', 'Analyzing e1', 'Waiting for the analyzer to start…', []]],
    'a successful retry follows the job'
  );
  const source = sources.find((s) => s.url.includes('/jobs/e1/events'));
  assert.ok(source, "the retried job's progress stream is opened");

  const listsBefore = server.count('GET', '/api/v1/sessions');
  server.library = { items: [], errored: [erroredJob('e1')] };
  source.emit('error', JSON.stringify({ code: 'ANALYSIS_FAILED', message: 'boom again' }));
  await drain();
  assert.ok(
    server.count('GET', '/api/v1/sessions') > listsBefore,
    'a job error refreshes the library'
  );
  assert.ok(erroredRow(doc, 'e1'), 'a retried job that fails again returns as a failed row');
}

// When the retried job finishes, the library refreshes and the take appears as a
// saved session.
async function retryThenDone() {
  const server = new FakeServer({ items: [], errored: [erroredJob('e1')] });
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs/e1/analyze')
      return jsonResponse({ job_id: 'e1' }, 202);
    if (method === 'GET' && path === '/api/v1/jobs/e1')
      return operationError(404, 'NOT_FOUND', 'gone');
    return undefined;
  });
  const { doc, sources } = await boot(server);
  erroredRow(doc, 'e1').querySelector('.va-row__retry').click();
  await drain();
  const source = sources.find((s) => s.url.includes('/jobs/e1/events'));
  server.library = { items: [summary('e1', '2026-06-01T10:00:00Z')], errored: [] };
  source.emit('done', JSON.stringify({ job_id: 'e1' }));
  await drain();
  assert.ok(libRow(doc, 'e1'), 'a finished retry shows up as a saved session in the library');
  assert.strictEqual(erroredRow(doc, 'e1'), null);
}

// A 409 saying the job is already on its way is not a failure: the row drops
// and the job is watched. A 409 saying it already finished drops the row and
// refreshes the library without watching.
async function retryBenignConflicts() {
  for (const [status, watches] of [
    ['queued', true],
    ['analyzing', true],
    ['transcribing', true],
    ['done', false],
  ]) {
    const server = new FakeServer({ items: [], errored: [erroredJob('e1')] });
    server.handlers.push(async (method, path) => {
      if (method === 'POST' && path === '/api/v1/jobs/e1/analyze') {
        return operationError(409, 'CONFLICT', 'Job is not errored', { status });
      }
      return undefined;
    });
    const { doc, sources } = await boot(server);
    // The conflict means the server no longer lists the job as errored.
    server.library = { items: [], errored: [] };
    const listsBefore = server.count('GET', '/api/v1/sessions');
    erroredRow(doc, 'e1').querySelector('.va-row__retry').click();
    await drain();
    assert.strictEqual(erroredRow(doc, 'e1'), null, `a ${status} conflict drops the row`);
    assert.ok(!showsError(doc), `a ${status} conflict is not reported as a failure`);
    const watched = sources.some((s) => s.url.includes('/jobs/e1/events'));
    assert.strictEqual(
      watched,
      watches,
      `a ${status} conflict ${watches ? 'watches' : 'does not watch'} the job`
    );
    if (!watches) {
      assert.ok(
        server.count('GET', '/api/v1/sessions') > listsBefore,
        'an already-done job refreshes the library'
      );
    }
  }
}

// A real refusal keeps the row, re-enables its controls, and reports the
// reason; an auth refusal reports the shared access-key guidance.
async function retryFailures() {
  const cases = [
    [
      operationError(409, 'CONFLICT', 'Job is not retryable', { status: 'error' }),
      'Job is not retryable',
    ],
    [operationError(401, 'UNAUTHORIZED', 'Unauthorized'), authErrorMessage(401)],
  ];
  for (const [response, reason] of cases) {
    const server = new FakeServer({ items: [], errored: [erroredJob('e1')] });
    server.handlers.push(async (method, path) => {
      if (method === 'POST' && path === '/api/v1/jobs/e1/analyze') return response.clone();
      return undefined;
    });
    const { doc } = await boot(server);
    erroredRow(doc, 'e1').querySelector('.va-row__retry').click();
    await drain();
    assert.ok(erroredRow(doc, 'e1'), 'a refused retry keeps the row');
    assert.notEqual(
      erroredRow(doc, 'e1').querySelector('.va-row__retry').getAttribute('aria-disabled'),
      'true',
      "the row's controls re-enable"
    );
    assert.deepStrictEqual(
      notices(doc),
      [['error', "Couldn't try e1 again", reason, ['Dismiss']]],
      'the refusal is an error notice with the reason'
    );
    erroredRow(doc, 'e1').querySelector('.va-row__retry').click();
    await drain();
    assert.strictEqual(
      server.count('POST', '/api/v1/jobs/e1/analyze'),
      2,
      'the row can be retried again'
    );
  }
}

const CASES = {
  'retry-then-fail-again': retryThenFailAgain,
  'retry-then-done': retryThenDone,
  'retry-benign-conflicts': retryBenignConflicts,
  'retry-failures': retryFailures,
};

runCase(CASES, process.argv[2]);
