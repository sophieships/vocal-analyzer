"""Node-driven runtime tests for sw.js (the app-shell service worker).

The pure policy is node-tested in test_sw_logic_js.py; this drives the
imperative shell itself with fetch/caches/Response stubs: the clone-before-put
contract (dropping .clone() blanks every online navigation), the offline
fallbacks (cached shell, then the 503 offline card), stale-cache eviction on
activate, the /api bypass, and cache-write failure (storage quota) never
downgrading a good network response. Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC_DIR = Path("src/vocal_analyzer/web/static")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');
const [staticDir] = process.argv.slice(2);

const ORIGIN = 'https://mac.tail1234.ts.net';

// ── service-worker global stubs ─────────────────────────────────────────────
const listeners = {};
global.self = {
  addEventListener: (name, fn) => { listeners[name] = fn; },
  skipWaiting: () => {},
  clients: { claimed: 0, claim() { this.claimed += 1; return Promise.resolve(); } },
  location: { origin: ORIGIN },
};
global.importScripts = (p) => {
  const full = path.resolve(staticDir, p);
  vm.runInThisContext(fs.readFileSync(full, 'utf8'), { filename: full });
};

class FakeResponse {
  constructor(body, init) {
    this.body = body;
    this.status = (init && init.status) || 200;
    this.headers = (init && init.headers) || {};
    this.ok = this.status >= 200 && this.status < 300;
    this.type = 'basic';
    this.cloned = false;
  }
  clone() {
    const copy = new FakeResponse(this.body, { status: this.status, headers: this.headers });
    copy.type = this.type;
    copy.isClone = true;
    this.cloned = true;
    return copy;
  }
}
global.Response = FakeResponse;

// caches: name -> Map(url -> response). caches.match scans every cache.
const cacheStores = new Map();
let putFailure = null; // set to an Error to make every cache.put reject
global.caches = {
  open: (name) => {
    if (!cacheStores.has(name)) cacheStores.set(name, new Map());
    const store = cacheStores.get(name);
    return Promise.resolve({
      put: (req, res) => {
        if (putFailure) return Promise.reject(putFailure);
        store.set(req.url, res);
        return Promise.resolve();
      },
    });
  },
  match: (req) => {
    for (const store of cacheStores.values()) {
      if (store.has(req.url)) return Promise.resolve(store.get(req.url));
    }
    return Promise.resolve(undefined);
  },
  keys: () => Promise.resolve([...cacheStores.keys()]),
  delete: (name) => Promise.resolve(cacheStores.delete(name)),
};

let fetchImpl = null;
global.fetch = (req) => fetchImpl(req);

const warns = [];
const realWarn = console.warn;
console.warn = (...args) => { warns.push(args.join(' ')); };

// ── load the worker ─────────────────────────────────────────────────────────
const swPath = path.resolve(staticDir, 'sw.js');
vm.runInThisContext(fs.readFileSync(swPath, 'utf8'), { filename: swPath });
const L = global.self.vaSwLogic;
assert.ok(listeners.install && listeners.activate && listeners.fetch,
  'all three handlers registered');

function fetchEvent(over) {
  const request = Object.assign({ method: 'GET', url: ORIGIN + '/', mode: 'navigate' }, over);
  return {
    request,
    responsePromise: null,
    respondWith(p) { this.responsePromise = Promise.resolve(p); },
  };
}
const tick = () => new Promise((r) => setImmediate(r));

async function main() {
  // activate: stale caches are deleted, the current cache survives, clients claimed.
  cacheStores.set('va-shell-v0', new Map([['x', 1]]));
  cacheStores.set(L.SHELL_CACHE, new Map());
  let waited = null;
  listeners.activate({ waitUntil: (p) => { waited = p; } });
  await waited;
  assert.ok(!cacheStores.has('va-shell-v0'), 'stale versioned cache evicted on activate');
  assert.ok(cacheStores.has(L.SHELL_CACHE), 'current cache kept on activate');
  assert.strictEqual(global.self.clients.claimed, 1, 'clients claimed');

  // Online navigation: network response served as-is, a CLONE cached (never
  // the instance handed to the page — consuming both bodies is the classic
  // SW footgun).
  const shell = new FakeResponse('<html>shell</html>');
  fetchImpl = () => Promise.resolve(shell);
  let ev = fetchEvent();
  listeners.fetch(ev);
  assert.strictEqual(await ev.responsePromise, shell,
    'network navigation served the live response');
  await tick();
  const cached = cacheStores.get(L.SHELL_CACHE).get(ORIGIN + '/');
  assert.ok(cached && cached.isClone, 'a clone (not the served instance) was cached');
  assert.ok(shell.cloned, 'the response was cloned before caching');

  // Offline navigation with a cached shell: serve the cache.
  fetchImpl = () => Promise.reject(new TypeError('network down'));
  ev = fetchEvent();
  listeners.fetch(ev);
  assert.strictEqual(await ev.responsePromise, cached,
    'offline navigation falls back to the cached shell');

  // Offline navigation with nothing cached: the self-contained 503 card.
  cacheStores.get(L.SHELL_CACHE).clear();
  ev = fetchEvent();
  listeners.fetch(ev);
  const card = await ev.responsePromise;
  assert.strictEqual(card.status, 503, 'offline card is a 503');
  assert.strictEqual(card.body, L.OFFLINE_HTML, 'offline card body is the shared OFFLINE_HTML');

  // Offline asset with nothing cached: the genuine network error propagates.
  ev = fetchEvent({ url: ORIGIN + '/home.js', mode: 'cors' });
  listeners.fetch(ev);
  await assert.rejects(ev.responsePromise, /network down/,
    'asset failure rethrows the fetch error');

  // Online asset: served and cached (a clone).
  const asset = new FakeResponse('js');
  fetchImpl = () => Promise.resolve(asset);
  ev = fetchEvent({ url: ORIGIN + '/home.js', mode: 'cors' });
  listeners.fetch(ev);
  assert.strictEqual(await ev.responsePromise, asset, 'online asset served live');
  await tick();
  assert.ok(cacheStores.get(L.SHELL_CACHE).get(ORIGIN + '/home.js').isClone,
    'asset cached as a clone');

  // /api and non-GET are never intercepted.
  ev = fetchEvent({ url: ORIGIN + '/api/v1/sessions', mode: 'cors' });
  listeners.fetch(ev);
  assert.strictEqual(ev.responsePromise, null, '/api requests are not intercepted');
  ev = fetchEvent({ method: 'POST', url: ORIGIN + '/api/v1/analyze' });
  listeners.fetch(ev);
  assert.strictEqual(ev.responsePromise, null, 'non-GET requests are not intercepted');

  // A cache-write failure (storage quota) must NOT downgrade a good network
  // response to the offline card — it warns and serves the response.
  putFailure = new Error('QuotaExceededError');
  const fresh = new FakeResponse('<html>fresh</html>');
  fetchImpl = () => Promise.resolve(fresh);
  ev = fetchEvent();
  listeners.fetch(ev);
  assert.strictEqual(await ev.responsePromise, fresh,
    'quota failure still serves the live response');
  await tick();
  assert.ok(warns.some((w) => w.indexOf('cache write failed') !== -1), 'quota failure is logged');
  putFailure = null;

  console.warn = realWarn;
  console.log('OK');
}

main().catch((err) => { console.warn = realWarn; console.error(err); process.exit(1); });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_sw_runtime(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(STATIC_DIR.resolve())],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
