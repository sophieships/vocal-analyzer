"""Node-driven unit tests for the deduped GET helper (vaDedupFetch).

Pins the coalescing contract the boot path relies on: concurrent GETs for the
same URL share ONE request, different URLs stay independent, a settled entry
is dropped (the next call re-fetches — coalescing, not caching), and non-2xx
responses reject with the status attached without poisoning later calls.
Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

DEDUP_FETCH_JS = Path("web/app/application/request-cache.ts")

HARNESS = r"""
const assert = require('assert');
const [p] = process.argv.slice(2);

// fetch stub: each call records its URL and hands back a deferred the test
// resolves explicitly, so "in flight" vs "settled" is under test control.
const calls = [];
globalThis.fetch = (url) => {
  const call = { url };
  call.promise = new Promise((resolve, reject) => {
    call.resolve = resolve;
    call.reject = reject;
  });
  calls.push(call);
  return call.promise;
};
global.window = undefined;

const cache = require(require('path').resolve(p)).createRequestCache();
const D = {
  json: (url, options = {}) => cache.read(url, async () => {
    const response = await globalThis.fetch(url);
    if (!response.ok) throw Object.assign(new Error('request failed'), {status: response.status});
    return response.json();
  }, options.ttlMs),
  invalidate: cache.invalidate,
};

const okResponse = (body) => ({ ok: true, json: async () => body });

(async () => {
  // Concurrent same-URL calls share one request; both get the parsed body.
  {
    const a = D.json('/api/v1/sessions?limit=50');
    const b = D.json('/api/v1/sessions?limit=50');
    assert.strictEqual(calls.length, 1);
    calls[0].resolve(okResponse({ items: [1, 2] }));
    assert.deepStrictEqual(await a, { items: [1, 2] });
    assert.deepStrictEqual(await b, { items: [1, 2] });
  }

  // A different URL is a different request — no cross-URL sharing.
  {
    const cfg = D.json('/api/v1/config');
    assert.strictEqual(calls.length, 2);
    calls[1].resolve(okResponse({ goal_profile: 'p' }));
    assert.deepStrictEqual(await cfg, { goal_profile: 'p' });
  }

  // After settling, the next call re-fetches (coalescing, not a cache).
  {
    const again = D.json('/api/v1/sessions?limit=50');
    assert.strictEqual(calls.length, 3);
    calls[2].resolve(okResponse({ items: [] }));
    assert.deepStrictEqual(await again, { items: [] });
  }

  // Non-2xx rejects with the status attached; every sharer sees it, and the
  // failure doesn't poison the next call.
  {
    const a = D.json('/api/v1/config');
    const b = D.json('/api/v1/config');
    assert.strictEqual(calls.length, 4);
    calls[3].resolve({ ok: false, status: 503 });
    for (const pending of [a, b]) {
      await assert.rejects(pending, (err) => err.status === 503);
    }
    const retry = D.json('/api/v1/config');
    assert.strictEqual(calls.length, 5);
    calls[4].resolve(okResponse({ ok: true }));
    assert.deepStrictEqual(await retry, { ok: true });
  }

  // ttlMs keeps the RESOLVED value shareable: a later reader (boot scripts
  // evaluate hundreds of ms apart) joins it without a new request…
  {
    const a = D.json('/api/v1/config', { ttlMs: 5000 });
    const fetches = calls.length;
    calls[calls.length - 1].resolve(okResponse({ whisper_model: 'tiny' }));
    await a;
    const later = D.json('/api/v1/config', { ttlMs: 5000 });
    assert.strictEqual(calls.length, fetches); // served from the ttl entry
    assert.deepStrictEqual(await later, { whisper_model: 'tiny' });

    // …until a write invalidates it — then the next call re-fetches.
    D.invalidate('/api/v1/config');
    const fresh = D.json('/api/v1/config', { ttlMs: 5000 });
    assert.strictEqual(calls.length, fetches + 1);
    calls[calls.length - 1].resolve(okResponse({ whisper_model: 'base' }));
    assert.deepStrictEqual(await fresh, { whisper_model: 'base' });
    D.invalidate('/api/v1/config');
  }

  // A ttl'd FAILURE is never retained — the next call retries.
  {
    const a = D.json('/api/v1/config', { ttlMs: 5000 });
    calls[calls.length - 1].resolve({ ok: false, status: 500 });
    await assert.rejects(a, (err) => err.status === 500);
    const retry = D.json('/api/v1/config', { ttlMs: 5000 });
    calls[calls.length - 1].resolve(okResponse({ ok: 1 }));
    assert.deepStrictEqual(await retry, { ok: 1 });
    D.invalidate('/api/v1/config');
  }

  // A network-level rejection propagates and clears the entry too.
  {
    const a = D.json('/api/v1/practice-records');
    calls[calls.length - 1].reject(new Error('offline'));
    await assert.rejects(a, /offline/);
    const retry = D.json('/api/v1/practice-records');
    assert.strictEqual(calls[calls.length - 1].url, '/api/v1/practice-records');
    calls[calls.length - 1].resolve(okResponse({ items: [] }));
    await retry;
  }

  console.log('OK');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


@pytest.mark.requires_node
def test_dedup_fetch(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(DEDUP_FETCH_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
