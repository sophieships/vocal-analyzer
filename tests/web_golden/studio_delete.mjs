// jsdom harness for the Studio library's optimistic-delete reconciliation.
// It loads web/app/studio/studio-library.ts through tsx, backed by the
// real HTTP application (whose read cache coalesces concurrent GETs, the layer
// the reconciliation must not trust blindly) over a controllable fetch, then
// drives the removeLocal → refresh sequence and asserts:
//   1. the deleted row does NOT reappear when the reconciling refresh fails;
//   2. a later successful refresh still reconciles to server truth;
//   3. an ambient /sessions GET already in flight at delete time (whose
//      response predates the delete) cannot be shared by the reconciling
//      refresh — the DELETE clears the application's read cache, so
//      reconciliation fetches fresh and the pruned row stays gone.
//
// Usage: node studio_delete.mjs   (no args; prints "OK" on success)

import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert';

import { JSDOM, VirtualConsole } from 'jsdom';
import { bootBodyKey, defaultBootBodies, jsonResponse } from './boot-fetch.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, '..', '..');

const html = `<!doctype html><html><body>
  <div id="studio-library"></div>
</body></html>`;

const virtualConsole = new VirtualConsole();
// The refresh-failure path logs a console.warn by design ("keeping the
// current list") — collect warnings rather than failing on them, and assert
// the expected one fired.
const warnings = [];
virtualConsole.on('warn', (...args) => warnings.push(args.map(String).join(' ')));
virtualConsole.on('error', (...args) => {
  process.stderr.write(`[console.error] ${args.map(String).join(' ')}\n`);
});
virtualConsole.on('jsdomError', (err) => {
  process.stderr.write(`[jsdom] ${err.stack || err.message}\n`);
});

// The current fetch behavior is swapped between phases via this holder.
let fetchImpl = null;

const dom = new JSDOM(html, {
  runScripts: 'dangerously',
  virtualConsole,
  // An http origin: the routes module rewrites an empty hash with replaceState, which jsdom
  // refuses on a file: URL.
  url: 'http://localhost/index.html',
  beforeParse(window) {
    const bodies = defaultBootBodies();
    window.fetch = (url, ...args) => {
      const key = bootBodyKey(String(url));
      if (key && key !== 'sessions') return jsonResponse(bodies[key]);
      return fetchImpl(url, ...args);
    };
  },
});

const { window } = dom;
Object.assign(globalThis, {
  window,
  document: window.document,
  localStorage: { getItem: () => null, setItem() {} },
});
console.warn = (...args) => warnings.push(args.map(String).join(' '));
const { application } = require(resolve(REPO_ROOT, 'web/app/application/bootstrap.ts'));
const { studioLibrary: Lib } = require(resolve(REPO_ROOT, 'web/app/studio/studio-library.ts'));

function rows() {
  return Array.from(window.document.querySelectorAll('.va-row[data-session-id]')).map((r) =>
    r.getAttribute('data-session-id')
  );
}

async function drain(rounds = 6) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
}

function listResponse(items) {
  // Node's global Response (jsdom does not expose one on window here).
  return new Response(JSON.stringify({ items, next_cursor: null }), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

function session(id) {
  return { id, filename: `${id}.wav`, timestamp: '2026-06-01T10:00:00Z' };
}

async function main() {
  assert.ok(Lib && typeof Lib.removeLocal === 'function', 'removeLocal is exported');

  // Phase 1: initial load paints two rows.
  fetchImpl = async () => listResponse([session('s1'), session('s2')]);
  Lib.init({ onSelect() {}, onDelete() {}, onCompare() {} });
  await drain();
  assert.deepStrictEqual(rows(), ['s1', 's2'], 'two sessions loaded');

  // Phase 2: the server confirmed s1's delete → optimistic removeLocal drops
  // its row immediately, before any refresh.
  Lib.removeLocal('s1');
  await drain(1);
  assert.deepStrictEqual(rows(), ['s2'], 'removeLocal drops the confirmed-gone row');

  // Phase 3: the reconciling refresh FAILS. The row must stay gone — a
  // transient failure keeps the (already-pruned) cache, it must not resurrect
  // the deleted row. This is the regression this phase guards.
  fetchImpl = async () => {
    throw new Error('network down');
  };
  await Lib.refresh();
  await drain();
  assert.deepStrictEqual(
    rows(),
    ['s2'],
    'a failed post-delete refresh does not resurrect the deleted row'
  );
  assert.ok(
    warnings.some((w) => w.includes('keeping the current list')),
    'the failed refresh logged the keep-the-cache warning'
  );

  // Phase 4: a LATER successful refresh still reconciles to server truth.
  // Re-seeds two fresh sessions for the coalescing phase below. Proves
  // removeLocal is optimistic, not a permanent client-side veto.
  fetchImpl = async () => listResponse([session('sA'), session('sB')]);
  await Lib.refresh();
  await drain();
  assert.deepStrictEqual(rows(), ['sA', 'sB'], 'a successful refresh reconciles to server truth');

  // Phase 5 (the coalescing window): an ambient /sessions GET is already in
  // flight when the delete confirms. Its response is the PRE-delete snapshot;
  // if the reconciling refresh shared it through the application's read
  // cache, the pruned row would blink back with no signal. The DELETE clears
  // that cache, so the reconciliation starts a FRESH fetch.
  let resolveStale;
  const staleGate = new Promise((r) => {
    resolveStale = r;
  });
  let fetchCount = 0;
  fetchImpl = (url, init) => {
    if (init?.method === 'DELETE') return Promise.resolve(new Response(null, { status: 204 }));
    fetchCount += 1;
    if (fetchCount === 1) {
      // The ambient request: held open across the delete, resolves with the
      // pre-delete snapshot (sA still present).
      return staleGate.then(() => listResponse([session('sA'), session('sB')]));
    }
    // Any later request (the reconciliation) sees the post-delete truth.
    return Promise.resolve(listResponse([session('sB')]));
  };

  // Ambient caller starts the stale GET (cached under the sessions path).
  const ambient = application.listSessions();
  assert.strictEqual(fetchCount, 1, 'the ambient GET is in flight');

  // Server confirms sA's delete → prune, then reconcile.
  await application.deleteSession('sA');
  Lib.removeLocal('sA');
  await drain(1);
  assert.deepStrictEqual(rows(), ['sB'], 'the confirmed-gone row is pruned');
  const reconciled = Lib.refresh();
  assert.strictEqual(
    fetchCount,
    2,
    'the reconciling refresh starts a FRESH fetch instead of sharing the stale in-flight GET'
  );
  await reconciled;
  // Now the stale ambient response lands, after the fresh one — it belongs to
  // the ambient caller only and must not repaint the library.
  resolveStale();
  await ambient;
  await drain();
  assert.deepStrictEqual(
    rows(),
    ['sB'],
    'the stale coalesced snapshot cannot resurrect the deleted row'
  );

  const all = Array.from({ length: 120 }, (_, i) => session('page-' + i));
  const cursors = [];
  fetchImpl = async (url) => {
    if (String(url).includes('practice-records'))
      return new Response(JSON.stringify({ items: [], deleted_ids: [] }), {
        headers: { 'Content-Type': 'application/json' },
      });
    const offset = Number(new URL(url, 'http://localhost').searchParams.get('cursor') || 0);
    cursors.push(offset);
    return new Response(
      JSON.stringify({
        items: all.slice(offset, offset + 50),
        next_cursor: offset + 50 < 120 ? String(offset + 50) : null,
      }),
      { headers: { 'Content-Type': 'application/json' } }
    );
  };
  await Lib.refresh();
  assert.strictEqual(rows().length, 120, 'all three pages render in Studio');
  assert.deepStrictEqual(cursors, [0, 50, 100]);
  process.stdout.write('OK\n');
}

main().catch((err) => {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
