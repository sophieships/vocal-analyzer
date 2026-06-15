"""Node-driven unit tests for the frontend prefs store + descriptor reducers.

The descriptor reducers (reorder/move/hide/add/swap) and the store's optimistic
update + reconcile/revert logic are pure and DOM-free, so they run under Node
with a stubbed fetch — no jsdom needed. Skips when node is unavailable.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path("src/vocal_analyzer/web/static")
DESCRIPTORS_JS = STATIC / "descriptors.js"
PREFS_JS = STATIC / "prefs.js"

# The buildless static JS files are browser IIFEs that attach to globalThis;
# vm.runInThisContext evaluates them in the harness's global scope so their
# exports become available without a build step or jsdom.
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [descPath, prefsPath] = process.argv.slice(2);
global.window = undefined; // force root = globalThis in the IIFEs

function loadGlobal(path) {
  vm.runInThisContext(fs.readFileSync(path, 'utf8'), { filename: path });
}

loadGlobal(descPath);
const D = globalThis.vaDescriptors;

const base = [
  { id: 'a', type: 'x', fields: ['f0'] },
  { id: 'b', type: 'y' },
  { id: 'c', type: 'z' },
];
const snapshot = JSON.stringify(base);

assert.deepStrictEqual(D.reorder(base, 0, 2).map((b) => b.id), ['b', 'c', 'a'], 'reorder');
assert.strictEqual(JSON.stringify(base), snapshot, 'reorder is pure');
assert.deepStrictEqual(D.move(base, 'a', 1).map((b) => b.id), ['b', 'a', 'c'], 'move');
assert.deepStrictEqual(D.hide(base, 'b').map((b) => b.id), ['a', 'c'], 'hide');
assert.deepStrictEqual(
  D.addBlock(base, { id: 'd', type: 'q' }).map((b) => b.id),
  ['a', 'b', 'c', 'd'],
  'addBlock appends',
);
assert.deepStrictEqual(
  D.addBlock(base, { id: 'a', type: 'q' }).map((b) => b.id),
  ['a', 'b', 'c'],
  'addBlock dedups by id',
);
assert.deepStrictEqual(
  D.setFields(base, 'a', ['f1', 'f2']).find((b) => b.id === 'a').fields,
  ['f1', 'f2'],
  'setFields',
);
const swapped = D.swapField(base, 'a', 'f0', 'vtl_cm');
assert.deepStrictEqual(swapped.find((b) => b.id === 'a').fields, ['vtl_cm'], 'swapField');
assert.deepStrictEqual(swapped.find((b) => b.id === 'b').fields, [], 'swapField leaves others');
assert.strictEqual(JSON.stringify(base), snapshot, 'swapField is pure');

// reorder clamps an out-of-range target index; move with an unknown id is a no-op clone
assert.deepStrictEqual(
  D.reorder(base, 0, 99).map((b) => b.id), ['b', 'c', 'a'], 'reorder clamps toIndex',
);
assert.deepStrictEqual(
  D.move(base, 'nope', 0).map((b) => b.id), ['a', 'b', 'c'], 'move unknown id is no-op',
);
assert.strictEqual(JSON.stringify(base), snapshot, 'reorder/move stay pure');

loadGlobal(prefsPath);
const makeStore = globalThis.vaCreatePrefsStore;

function resp(ok, payload, status) {
  return Promise.resolve({
    ok: ok,
    status: status || (ok ? 200 : 422),
    json: () => Promise.resolve(payload),
  });
}

(async () => {
  const loaded = {
    schema_version: 1,
    target_overrides: {},
    layout: {},
    display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'phrase' },
  };

  // load() caches and notifies
  const seen = [];
  const store = makeStore({ fetch: () => resp(true, loaded), url: (p) => p });
  const unsub = store.subscribe((s) => seen.push(s));
  await store.load();
  assert.deepStrictEqual(store.get(), loaded, 'load caches');
  assert.strictEqual(seen.length, 1, 'load notifies subscribers');

  // subscribe fires immediately once state is present
  let immediate = null;
  store.subscribe((s) => { immediate = s; });
  assert.deepStrictEqual(immediate, loaded, 'subscribe fires immediately');
  unsub();

  // optimistic patch: optimistic applied, then reconciled to server response
  const server = {
    schema_version: 1,
    target_overrides: { pitch: { low: 145, high: 175 } },
    layout: {},
    display: loaded.display,
  };
  const optimistic = {
    schema_version: 1,
    target_overrides: { pitch: { low: 140, high: 170 } },
    layout: {},
    display: loaded.display,
  };
  const notes = [];
  const store2 = makeStore({ fetch: () => resp(true, server), url: (p) => p });
  store2.subscribe((s) => notes.push(s));
  const result = await store2.patch(
    { target_overrides: { pitch: { low: 145, high: 175 } } },
    optimistic,
  );
  assert.deepStrictEqual(result, server, 'patch resolves to server state');
  assert.deepStrictEqual(store2.get(), server, 'patch reconciles cache');
  assert.deepStrictEqual(notes[0], optimistic, 'optimistic update notified first');
  assert.deepStrictEqual(notes[notes.length - 1], server, 'server state notified last');

  // patch failure reverts to prior state and reports the error
  const errs = [];
  const prior = { schema_version: 1, target_overrides: {}, layout: {}, display: loaded.display };
  const store3 = makeStore({
    fetch: (u, opts) =>
      opts && opts.method === 'PATCH'
        ? resp(false, { code: 'preferences_validation', error: 'bad' }, 422)
        : resp(true, prior),
    url: (p) => p,
    onError: (e) => errs.push(e),
  });
  await store3.load();
  let threw = false;
  try {
    await store3.patch(
      { display: { resonance_unit: 'furlongs' } },
      {
        schema_version: 1,
        target_overrides: {},
        layout: {},
        display: { resonance_unit: 'vtl_cm', default_timeline_zoom: 'phrase' },
      },
    );
  } catch (e) {
    threw = true;
  }
  assert.ok(threw, 'failed patch rejects');
  assert.deepStrictEqual(store3.get(), prior, 'failed patch reverts to prior state');
  assert.strictEqual(errs.length, 1, 'onError called once on failure');

  // load() rejects on a non-ok response (no silent default)
  const store4 = makeStore({ fetch: () => resp(false, {}, 500), url: (p) => p });
  let loadThrew = false;
  try {
    await store4.load();
  } catch (e) {
    loadThrew = true;
  }
  assert.ok(loadThrew, 'load rejects on non-ok response');
  assert.strictEqual(store4.get(), null, 'failed load leaves state unset');

  // load() is idempotent: concurrent/repeat calls share ONE request so the
  // boot surfaces that each await prefs don't multiply GET /preferences.
  let loadCalls = 0;
  const store6 = makeStore({
    fetch: () => { loadCalls += 1; return resp(true, loaded); },
    url: (p) => p,
  });
  const p1 = store6.load();
  const p2 = store6.load();
  assert.strictEqual(p1, p2, 'concurrent load() calls share one promise');
  await Promise.all([p1, p2]);
  await store6.load(); // already resolved -> still no new request
  assert.strictEqual(loadCalls, 1, 'load() fetches once and caches');

  // A failed load resets the cache so a later call actually retries.
  let retryCalls = 0;
  const store7 = makeStore({
    fetch: () => {
      retryCalls += 1;
      return retryCalls === 1 ? resp(false, {}, 500) : resp(true, loaded);
    },
    url: (p) => p,
  });
  let firstFailed = false;
  try { await store7.load(); } catch (e) { firstFailed = true; }
  assert.ok(firstFailed, 'first load rejects');
  await store7.load();
  assert.strictEqual(retryCalls, 2, 'load() retries after a failed load');
  assert.deepStrictEqual(store7.get(), loaded, 'retry populates state');

  // patch with no optimistic value: no pre-notify, cache jumps straight to server
  const serverOnly = {
    schema_version: 1, target_overrides: {}, layout: {}, display: loaded.display,
  };
  const store5notes = [];
  const store5 = makeStore({ fetch: () => resp(true, serverOnly), url: (p) => p });
  store5.subscribe((s) => store5notes.push(s));
  await store5.patch({ display: serverOnly.display });
  assert.strictEqual(store5notes.length, 1, 'no-optimistic patch notifies once (server only)');
  assert.deepStrictEqual(store5.get(), serverOnly, 'no-optimistic patch reconciles');

  console.log('OK');
})().catch((e) => {
  console.error((e && e.stack) || e);
  process.exit(1);
});
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_descriptor_reducers_and_prefs_store(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(DESCRIPTORS_JS), str(PREFS_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (
        f"node harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "OK" in result.stdout
