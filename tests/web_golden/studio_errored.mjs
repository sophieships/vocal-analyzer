// jsdom harness for the Studio library's failed rows (SYSTEM-STATES.md §2). It loads
// web/app/studio/studio-library.ts through tsx against a controllable session
// list, then drives, in order:
//   1. render: an errored job renders in its week as a failed row with the
//      "Couldn't finish" chip and its reason (via textContent — no raw HTML), never as a
//      selectable session row;
//   2. retry: Try again reports the job id to app.ts (onRetry) and
//      optimistically drops the row;
//   3. delete: the row's trash asks with the delete prompt, whose Delete reports the id to app.ts (onDelete), and
//      removeLocal prunes the errored row — a failing reconcile refresh must
//      not resurrect it.
//
// Usage: node studio_errored.mjs   (no args; prints "OK" on success)

import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert';

import { JSDOM, VirtualConsole } from 'jsdom';
import installDialogStub from './dialog-stub.cjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, '..', '..');

const html = `<!doctype html><html><body>
  <div id="studio-library"></div>
</body></html>`;

const virtualConsole = new VirtualConsole();
const warnings = [];
virtualConsole.on('warn', (...args) => warnings.push(args.map(String).join(' ')));
virtualConsole.on('error', (...args) => {
  process.stderr.write(`[console.error] ${args.map(String).join(' ')}\n`);
});
virtualConsole.on('jsdomError', (err) => {
  process.stderr.write(`[jsdom] ${err.stack || err.message}\n`);
});

let fetchImpl = null;

const dom = new JSDOM(html, {
  runScripts: 'dangerously',
  virtualConsole,
  // An http origin: the routes module rewrites an empty hash with replaceState, which jsdom
  // refuses on a file: URL.
  url: 'http://localhost/index.html',
  beforeParse(window) {
    window.fetch = (...args) => fetchImpl(...args);
  },
});

const { window } = dom;
installDialogStub(window);
Object.assign(globalThis, {
  window,
  document: window.document,
  localStorage: { getItem: () => null, setItem() {} },
});
window.Element.prototype.scrollIntoView = function () {};
console.warn = (...args) => warnings.push(args.map(String).join(' '));
const { installApplication, application } = require(
  resolve(REPO_ROOT, 'web/app/application/bootstrap.ts')
);
installApplication({
  ...application,
  listSessions: async (cursor) => {
    const response = await fetchImpl('/api/v1/sessions' + (cursor ? '?cursor=' + cursor : ''));
    if (!response.ok) throw new Error('Session list failed');
    return response.json();
  },
  listPracticeRecords: async () => ({ items: [] }),
  listActiveJobs: async () => ({ items: [] }),
});
const { studioLibrary: Lib } = require(resolve(REPO_ROOT, 'web/app/studio/studio-library.ts'));

function erroredRows() {
  return Array.from(window.document.querySelectorAll('.va-row[data-errored-id]')).map((r) =>
    r.getAttribute('data-errored-id')
  );
}
function sessionRows() {
  return Array.from(window.document.querySelectorAll('.va-row[data-session-id]')).map((r) =>
    r.getAttribute('data-session-id')
  );
}
function erroredRow(id) {
  return window.document.querySelector(`.va-row[data-errored-id="${id}"]`);
}
// Presses a row's trash, then the delete prompt's Delete.
function pressDelete(id) {
  const trash = erroredRow(id).querySelector('.va-row__delete');
  assert.strictEqual(trash.getAttribute('aria-label'), 'Delete ' + id);
  trash.click();
  const prompt = window.document.querySelector('dialog[open].va-confirm');
  assert.ok(prompt, 'the trash opens the delete prompt');
  assert.strictEqual(
    prompt.querySelector('.va-sheet__title').textContent,
    'Delete this recording?'
  );
  assert.strictEqual(
    prompt.querySelector('.va-sheet__body').textContent,
    id + ". Its file and its failed analysis are deleted. This can't be undone."
  );
  [...prompt.querySelectorAll('.va-confirm__actions button')]
    .find((b) => b.textContent === 'Delete')
    .click();
}

async function drain(rounds = 6) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
}

function listResponse(body) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

function session(id) {
  return { id, filename: `${id}.wav`, timestamp: '2026-06-01T10:00:00Z' };
}
function errored(id, message) {
  return {
    id,
    label: null,
    filename: `${id}.wav`,
    timestamp: '2026-06-01T10:00:00Z',
    error: message,
    has_audio: true,
  };
}

async function main() {
  assert.ok(Lib, 'library module booted');

  const retried = [];
  const deleted = [];

  // Phase 1 — render: one saved session + two failed analyses.
  fetchImpl = async () =>
    listResponse({
      items: [session('s1')],
      errored: [errored('e1', 'Analysis failed: dispersion crash'), errored('e2', 'boom')],
    });
  Lib.init({
    onSelect() {},
    onDelete(ids) {
      deleted.push(ids);
    },
    onCompare() {},
    onRetry(id) {
      retried.push(id);
    },
  });
  await drain();

  assert.deepStrictEqual(sessionRows(), ['s1'], 'the saved session renders as an ordinary row');
  assert.deepStrictEqual(erroredRows(), ['e1', 'e2'], 'both failed analyses render as rows');

  // The chip names the state and the reason is present as text (textContent, not raw HTML).
  assert.strictEqual(erroredRow('e1').querySelector('.va-chip').textContent, "Couldn't finish");
  assert.strictEqual(
    erroredRow('e1').querySelector('.va-row__reason').textContent,
    'Analysis failed: dispersion crash',
    'the failure reason is shown verbatim'
  );
  assert.strictEqual(erroredRow('e1').querySelector('.va-row__name').textContent, 'e1');
  assert.strictEqual(
    erroredRow('e1').querySelector('.va-row__main').tagName,
    'DIV',
    'a failed row does not open'
  );

  // Phase 2 — retry: Try again reports the id to app.ts (onRetry) and
  // app.ts's removeErrored drops the row optimistically.
  const retryBtn = erroredRow('e1').querySelector('.va-row__retry');
  assert.ok(retryBtn, 'the errored row has a Try again control');
  assert.strictEqual(retryBtn.textContent, 'Try again');
  assert.strictEqual(retryBtn.getAttribute('aria-label'), 'Try again e1');
  retryBtn.dispatchEvent(new window.Event('click'));
  await drain();
  assert.deepStrictEqual(retried, ['e1'], 'Retry reports the job id to app.ts');

  Lib.removeErrored('e1');
  await drain(1);
  assert.deepStrictEqual(erroredRows(), ['e2'], 'removeErrored drops the retried row');

  // Phase 3 — delete: the trash asks first, and the prompt's Delete routes through app.ts's
  // shared onDelete; removeLocal prunes the errored row (a failing reconcile refresh must not
  // resurrect it).
  pressDelete('e2');
  await drain();
  assert.deepStrictEqual(deleted, [['e2']], 'Delete reports the job id');

  Lib.removeLocal('e2'); // app.ts's confirmed-delete optimistic drop
  await drain(1);
  assert.deepStrictEqual(erroredRows(), [], 'removeLocal prunes the errored row too');
  fetchImpl = async () => {
    throw new Error('network down');
  };
  await Lib.refresh();
  await drain();
  assert.deepStrictEqual(
    erroredRows(),
    [],
    'a failed post-delete refresh does not resurrect the errored row'
  );

  // Phase 4 — busy: while a retry request is outstanding (app.ts drives the
  // flag), the row's controls disable so a double-click can't double-submit.
  fetchImpl = async () => listResponse({ items: [], errored: [errored('b1', 'boom')] });
  await Lib.refresh();
  await drain();
  Lib.setErroredBusy('b1', true);
  await drain(1);
  const busyRetry = erroredRow('b1').querySelector('.va-row__retry');
  const busyMore = erroredRow('b1').querySelector('.va-row__end');
  assert.strictEqual(
    busyRetry.getAttribute('aria-disabled'),
    'true',
    'Try again disables while the request is in flight'
  );
  assert.strictEqual(
    busyMore.getAttribute('aria-disabled'),
    'true',
    'the trash disables while the request is in flight'
  );
  const retriesBefore = retried.length;
  busyRetry.dispatchEvent(new window.Event('click'));
  await drain(1);
  assert.strictEqual(retried.length, retriesBefore, "a busy row's Retry click is ignored");
  Lib.setErroredBusy('b1', false);
  await drain(1);
  assert.notEqual(
    erroredRow('b1').querySelector('.va-row__retry').getAttribute('aria-disabled'),
    'true',
    'clearing the busy flag re-enables the controls'
  );

  // Phase 5 — pruned audio: has_audio:false means a Retry could only 404, so
  // the row is delete-only with an honest hint. Also: an errored-only library
  // still shows the row (never the empty state).
  const noAudio = errored('only', 'boom');
  noAudio.has_audio = false;
  fetchImpl = async () => listResponse({ items: [], errored: [noAudio] });
  await Lib.refresh();
  await drain();
  assert.deepStrictEqual(erroredRows(), ['only'], 'an errored-only library shows the row');
  assert.ok(
    !window.document.body.textContent.includes('No recordings yet'),
    'an errored-only library is not empty'
  );
  assert.strictEqual(sessionRows().length, 0, 'no session rows when there are no saved sessions');
  const prunedRow = erroredRow('only');
  assert.strictEqual(
    prunedRow.querySelector('.va-row__retry'),
    null,
    'a row without audio offers no Try again'
  );
  assert.ok(prunedRow.querySelector('.va-row__end'), 'the ⋯ delete stays available');
  assert.ok(
    prunedRow.textContent.includes('The audio is gone, so this can only be deleted.'),
    'the delete-only hint explains why Retry is missing'
  );

  const full = { ...errored('saved', 'Storage is full.'), code: 'STORAGE_QUOTA' };
  fetchImpl = async () =>
    listResponse({
      items: [],
      errored: [
        full,
        { ...full, id: 'lost', has_audio: false },
        { ...full, id: 'unknown', has_audio: undefined },
      ],
    });
  await Lib.refresh();
  await drain();
  assert.equal(erroredRow('lost').querySelector('.va-row__retry'), null);
  assert.equal(erroredRow('unknown').querySelector('.va-row__retry'), null);
  erroredRow('saved').querySelector('.va-row__retry').click();
  assert.strictEqual(retried.at(-1), 'saved');

  process.stdout.write('OK\n');
}

main().catch((err) => {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
