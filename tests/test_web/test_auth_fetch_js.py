"""Node-driven unit tests for auth-fetch.ts (the shared-secret header wrapper).

Covers the pure request/header decisions and the fetch wrapper's behaviour
against a fake window + localStorage, without a DOM. Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

AUTH_FETCH_JS = Path("web/app/shared/auth-fetch.ts")

HARNESS = r"""
const { resolve: resolvePath } = require('path');
const assert = require('assert');
const [p] = process.argv.slice(2);
const A = require(resolvePath(p));

// ── isMutatingApiRequest ────────────────────────────────────────────────────
['POST', 'PUT', 'PATCH', 'DELETE'].forEach((m) => {
  assert.strictEqual(A.isMutatingApiRequest(m, '/api/v1/jobs'), true, m + ' /api is mutating');
  assert.strictEqual(A.isMutatingApiRequest(m.toLowerCase(), '/api/v1/jobs'), true, 'lowercase');
});
assert.strictEqual(A.isMutatingApiRequest('GET', '/api/v1/sessions'), false, 'GET is read-only');
assert.strictEqual(A.isMutatingApiRequest('HEAD', '/api/v1/sessions'), false);
assert.strictEqual(A.isMutatingApiRequest('POST', '/index.html'), false, 'non-api path skipped');
assert.strictEqual(A.isMutatingApiRequest('POST', '/docs/metrics'), false, 'docs skipped');
// absolute URL forms resolve to their pathname
assert.strictEqual(A.isMutatingApiRequest('DELETE', 'https://host.ts.net/api/v1/sessions/x'), true);
assert.strictEqual(A.isMutatingApiRequest('POST', 'https://host.ts.net/other'), false);

// ── withAuthHeader ──────────────────────────────────────────────────────────
// plain-object headers preserved, key added, input not mutated
const init = { method: 'POST', headers: { 'Content-Type': 'application/json' } };
const out = A.withAuthHeader(init, 'k1');
assert.strictEqual(out.headers['X-Vocal-Auth'], 'k1');
assert.strictEqual(out.headers['Content-Type'], 'application/json');
assert.strictEqual(out.method, 'POST');
assert.ok(!('X-Vocal-Auth' in init.headers), 'original init headers untouched');
// no headers at all
assert.strictEqual(A.withAuthHeader({ method: 'PATCH' }, 'k2').headers['X-Vocal-Auth'], 'k2');
assert.strictEqual(A.withAuthHeader(undefined, 'k3').headers['X-Vocal-Auth'], 'k3');
// array-of-pairs headers
const arr = A.withAuthHeader({ headers: [['A', '1']] }, 'k4');
assert.strictEqual(arr.headers['A'], '1');
assert.strictEqual(arr.headers['X-Vocal-Auth'], 'k4');

// ── getKey / setKey against a fake localStorage ─────────────────────────────
function fakeWin() {
  const store = {};
  return {
    localStorage: {
      getItem: (k) => (k in store ? store[k] : null),
      setItem: (k, v) => { store[k] = String(v); },
      removeItem: (k) => { delete store[k]; },
    },
    _store: store,
  };
}
const w = fakeWin();
assert.strictEqual(A.getKey(w), null, 'no key initially');
A.setKey(w, '  secret  ');
assert.strictEqual(A.getKey(w), 'secret', 'trimmed on write');
assert.strictEqual(w._store[A.STORAGE_KEY], 'secret');
A.setKey(w, '   ');
assert.strictEqual(A.getKey(w), null, 'blank clears the key');
// getKey survives a throwing localStorage (private mode)
const throwing = { localStorage: { getItem() { throw new Error('nope'); } } };
assert.strictEqual(A.getKey(throwing), null, 'throwing store -> null');

// ── authorizedFetch: attaches header only on mutating API requests with a key ─
function authorizedWin(key) {
  const calls = [];
  const w = fakeWin();
  if (key) A.setKey(w, key);
  w.fetch = function (input, init) { calls.push({ input, init }); return 'RESP'; };
  w.fetch = A.authorizedFetch(w.fetch, w);
  return { w, calls };
}

// with a key: mutating api request gets the header
let env = authorizedWin('topsecret');
assert.strictEqual(env.w.fetch('/api/v1/jobs', { method: 'POST' }), 'RESP', 'passes result');
assert.strictEqual(env.calls[0].init.headers['X-Vocal-Auth'], 'topsecret');

// with a key: GET is left untouched (no header, original init object passed)
env = authorizedWin('topsecret');
const getInit = { method: 'GET' };
env.w.fetch('/api/v1/sessions', getInit);
assert.strictEqual(env.calls[0].init, getInit, 'GET init passed unchanged (same reference)');

// with a key: non-api mutation untouched
env = authorizedWin('topsecret');
env.w.fetch('/upload', { method: 'POST' });
assert.ok(!env.calls[0].init.headers || !env.calls[0].init.headers['X-Vocal-Auth'],
  'non-api POST gets no auth header');

// without a key: mutating api request is left as-is (localhost zero-config)
env = authorizedWin(null);
const noKeyInit = { method: 'POST' };
env.w.fetch('/api/v1/jobs', noKeyInit);
assert.strictEqual(env.calls[0].init, noKeyInit, 'no key -> init passed unchanged');

// Creating another authorized wrapper preserves the existing fetch.
env = authorizedWin('topsecret');
const wrapped = env.w.fetch;
A.authorizedFetch(env.w.fetch, env.w);
assert.strictEqual(env.w.fetch, wrapped, 'wrapper creation leaves the supplied fetch unchanged');

// ── authErrorMessage: one shared message, auth statuses only ────────────────
const msg401 = A.authErrorMessage(401);
const msg403 = A.authErrorMessage(403);
assert.ok(msg401 && msg401.indexOf('Settings') !== -1, '401 points at Settings');
assert.ok(msg401.indexOf('Remote access') !== -1, '401 names the Remote access section');
assert.ok(msg403 && msg403.indexOf('Remote access') !== -1, '403 points at Remote access');
assert.notStrictEqual(msg401, msg403, 'missing key vs refused key read differently');
[400, 404, 422, 500, undefined, null].forEach((s) => {
  assert.strictEqual(A.authErrorMessage(s), null, 'non-auth status ' + s + ' -> null');
});

console.log('OK');
"""


@pytest.mark.requires_node
def test_auth_fetch(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(AUTH_FETCH_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
