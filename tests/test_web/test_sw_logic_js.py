"""Node-driven unit tests for sw-logic.js (the service-worker request policy).

Covers the pure request classification and cache decisions the app-shell worker
(sw.js) acts on — without a service-worker runtime. Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SW_LOGIC_JS = Path("src/vocal_analyzer/web/static/sw-logic.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const L = globalThis.vaSwLogic;

const ORIGIN = 'https://mac.tail1234.ts.net';
function req(over) {
  var base = { method: 'GET', url: ORIGIN + '/home.js', origin: ORIGIN, mode: 'cors' };
  return Object.assign(base, over);
}
function classify(over) { return L.classifyRequest(req(over)); }

// Static same-origin assets are cache-backed.
assert.strictEqual(classify(), 'asset', 'same-origin JS is an asset');
assert.strictEqual(classify({ url: ORIGIN + '/dist/app.css' }), 'asset');
assert.strictEqual(classify({ url: ORIGIN + '/manifest.json' }), 'asset');
assert.strictEqual(classify({ url: ORIGIN + '/fonts/x.woff2' }), 'asset');

// Full-page loads are navigations.
assert.strictEqual(classify({ url: ORIGIN + '/', mode: 'navigate' }), 'navigate');

// The API, SSE streams, and the realtime WS upgrade all live under /api and are
// never touched (they must reach the server live and must never be cached).
assert.strictEqual(classify({ url: ORIGIN + '/api/v1/sessions' }), 'bypass');
assert.strictEqual(
  classify({ url: ORIGIN + '/api/v1/jobs/abc/events', mode: 'navigate' }),
  'bypass',
  'an /api path is bypassed even if the mode looks like a navigate');
assert.strictEqual(classify({ url: ORIGIN + '/api/v1/realtime/ws' }), 'bypass');

// Non-GET (uploads, deletes) and cross-origin are bypassed.
assert.strictEqual(classify({ method: 'POST', url: ORIGIN + '/api/v1/analyze' }), 'bypass');
assert.strictEqual(classify({ method: 'DELETE' }), 'bypass');
assert.strictEqual(classify({ url: 'https://cdn.other.test/x.js' }), 'bypass', 'cross-origin');
// A same-origin request with no declared origin still classifies (origin check
// is skipped when the caller cannot supply one).
assert.strictEqual(L.classifyRequest({ method: 'GET', url: ORIGIN + '/home.js' }), 'asset');
// A malformed URL never throws — it bypasses.
assert.strictEqual(L.classifyRequest({ method: 'GET', url: 'not a url' }), 'bypass');
// Missing/empty input is safe.
assert.strictEqual(L.classifyRequest(), 'bypass');

// isCacheableResponse: only real same-origin 200s.
assert.strictEqual(L.isCacheableResponse({ ok: true, type: 'basic' }), true);
assert.strictEqual(L.isCacheableResponse({ ok: true, type: 'default' }), true);
assert.strictEqual(L.isCacheableResponse({ ok: false, type: 'basic' }), false, 'a 404 not cached');
assert.strictEqual(L.isCacheableResponse({ ok: true, type: 'opaque' }), false, 'opaque not cached');
assert.strictEqual(L.isCacheableResponse(null), false);

// Cache naming: versioned, and currentCaches names exactly the live cache.
assert.ok(L.SHELL_CACHE.indexOf(L.CACHE_VERSION) !== -1, 'cache name carries the version');
assert.deepStrictEqual(L.currentCaches(), [L.SHELL_CACHE]);

// The offline card is a self-contained HTML string (no external assets under
// the app's strict same-origin expectations).
assert.strictEqual(typeof L.OFFLINE_HTML, 'string');
assert.ok(L.OFFLINE_HTML.length > 0);
assert.ok(/offline/i.test(L.OFFLINE_HTML), 'offline card names its state');
assert.strictEqual(L.OFFLINE_HTML.indexOf('http://'), -1, 'no external http refs');
assert.strictEqual(L.OFFLINE_HTML.indexOf('https://'), -1, 'no external https refs');

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_sw_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(SW_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
