"""Node-driven unit tests for the gender-coding preference resolver.

vaGenderPrefs resolves the effective per-surface gender-coding flag from the
per-surface override (preferences.json surface_display) layered over the
global default (config.toml show_classification). Pure + fetch-stubbed, so it
runs under Node without jsdom. Skips when node is unavailable.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path("src/vocal_analyzer/web/static")
PREFS_JS = STATIC / "prefs.js"
GENDER_PREFS_JS = STATIC / "gender-prefs.js"

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [prefsPath, genderPath] = process.argv.slice(2);
global.window = undefined; // force root = globalThis in the IIFEs

function loadGlobal(path) {
  vm.runInThisContext(fs.readFileSync(path, 'utf8'), { filename: path });
}
loadGlobal(prefsPath);
loadGlobal(genderPath);

const makePrefs = globalThis.vaCreatePrefsStore;
const makeGender = globalThis.vaCreateGenderPrefs;

function resp(ok, payload, status) {
  return Promise.resolve({
    ok: ok,
    status: status || (ok ? 200 : 500),
    json: () => Promise.resolve(payload),
  });
}

// resolve(): override wins; inherit follows the global; unknown global -> null.
const resolve = makeGender({ fetch: null, prefs: null }).resolve;
assert.strictEqual(resolve('on', false), true, 'pinned on beats global off');
assert.strictEqual(resolve('off', true), false, 'pinned off beats global on');
assert.strictEqual(resolve('inherit', true), true);
assert.strictEqual(resolve('inherit', false), false);
assert.strictEqual(resolve('inherit', null), null, 'unknown global stays unknown');
assert.strictEqual(resolve(undefined, true), true, 'missing override inherits');

(async () => {
  const prefsDoc = {
    schema_version: 2,
    target_overrides: {},
    layout: {},
    display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'phrase' },
    surface_display: {
      studio: { gender_coding: 'off' },
      practice: { gender_coding: 'inherit', feedback_mode: 'blind' },
    },
  };

  // effective(): per-surface override over the /config global.
  const calls = [];
  const fetchStub = (url, opts) => {
    calls.push({ url, opts });
    if (url === '/config' && (!opts || !opts.method)) {
      return resp(true, { show_classification: true });
    }
    if (url === '/config') {
      return resp(true, { show_classification: JSON.parse(opts.body).show_classification });
    }
    if (opts && opts.method === 'PATCH') {
      const body = JSON.parse(opts.body);
      const next = JSON.parse(JSON.stringify(prefsDoc));
      next.surface_display = next.surface_display || {};
      Object.keys(body.surface_display || {}).forEach((s) => {
        // Mimic the server's per-FIELD merge: a patch names only the fields it
        // sets; the surface's other stored fields survive. null clears the entry.
        if (body.surface_display[s] === null) delete next.surface_display[s];
        else next.surface_display[s] = Object.assign(
          {}, next.surface_display[s], body.surface_display[s]);
      });
      return resp(true, next);
    }
    return resp(true, prefsDoc);
  };
  const prefs = makePrefs({ fetch: fetchStub, url: (p) => p });
  const G = makeGender({ fetch: fetchStub, prefs, configUrl: () => '/config' });

  assert.strictEqual(G.effective('studio'), null, 'nothing loaded -> unknown');
  await G.ready();
  assert.strictEqual(G.globalDefault(), true, 'config loaded');
  assert.strictEqual(G.effective('studio'), false, 'studio pinned off beats global on');
  assert.strictEqual(G.effective('home'), true, 'home inherits the global');
  assert.strictEqual(G.overrideMode('studio'), 'off');
  assert.strictEqual(G.overrideMode('home'), 'inherit');

  // ready() is cached: no duplicate /config fetches.
  const configCalls = () =>
    calls.filter((c) => c.url === '/config' && (!c.opts || !c.opts.method)).length;
  const before = configCalls();
  await G.ready();
  assert.strictEqual(configCalls(), before, 'ready() shares one config fetch');

  // setSurface(): pins an exception (optimistic), inherit clears it.
  await G.setSurface('home', 'off');
  assert.strictEqual(G.effective('home'), false, 'home pinned off');
  const patchBodies = calls
    .filter((c) => c.opts && c.opts.method === 'PATCH')
    .map((c) => JSON.parse(c.opts.body));
  assert.deepStrictEqual(patchBodies[patchBodies.length - 1],
    { surface_display: { home: { gender_coding: 'off' } } });
  await G.setSurface('home', 'inherit');
  assert.strictEqual(G.effective('home'), true, 'cleared back to inherit');
  // The inherit reset is per-field, never a null entry-clear (a null would
  // wipe the surface's other stored fields, e.g. Practice's feedback_mode).
  const inheritPatch = calls.filter((c) => c.opts && c.opts.method === 'PATCH').pop();
  assert.deepStrictEqual(JSON.parse(inheritPatch.opts.body),
    { surface_display: { home: { gender_coding: 'inherit' } } },
    'inherit reset names only gender_coding');

  // setGlobal(): PUTs config AND resets every surface override to inherit.
  await G.setGlobal(false);
  assert.strictEqual(G.globalDefault(), false, 'global flipped');
  assert.strictEqual(G.effective('studio'), false, 'studio override cleared -> inherits off');
  const putCall = calls.find((c) => c.opts && c.opts.method === 'PUT');
  assert.deepStrictEqual(JSON.parse(putCall.opts.body), { show_classification: false });
  const lastPatch = calls.filter((c) => c.opts && c.opts.method === 'PATCH').pop();
  assert.deepStrictEqual(JSON.parse(lastPatch.opts.body),
    {
      surface_display: {
        home: { gender_coding: 'inherit' },
        studio: { gender_coding: 'inherit' },
        practice: { gender_coding: 'inherit' },
      },
    },
    'global change resets gender coding per field on every surface');
  // The Settings flip must not cost Practice its saved feedback mode.
  const afterGlobal = prefs.get();
  assert.strictEqual(
    afterGlobal.surface_display.practice.feedback_mode, 'blind',
    'feedback_mode survives the global gender reset');

  // subscribe(): fires on prefs changes.
  let pings = 0;
  const unsub = G.subscribe(() => { pings += 1; });
  await G.setSurface('practice', 'on');
  assert.ok(pings > 0, 'subscriber notified on override change');
  unsub();

  // A failing /config leaves the global unknown and retries on the next ready().
  let configAttempts = 0;
  const flakyFetch = (url, opts) => {
    if (url === '/config') {
      configAttempts += 1;
      if (configAttempts === 1) return resp(false, {}, 500);
      return resp(true, { show_classification: false });
    }
    return resp(true, prefsDoc);
  };
  const prefs2 = makePrefs({ fetch: flakyFetch, url: (p) => p });
  const G2 = makeGender({ fetch: flakyFetch, prefs: prefs2, configUrl: () => '/config' });
  await G2.ready();
  assert.strictEqual(G2.effective('home'), null, 'failed config -> unknown, not guessed');
  await G2.ready();
  assert.strictEqual(G2.effective('home'), false, 'retry resolved the global');

  console.log('OK');
})().catch((e) => {
  console.error((e && e.stack) || e);
  process.exit(1);
});
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_gender_prefs_resolver(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(PREFS_JS), str(GENDER_PREFS_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (
        f"node harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "OK" in result.stdout
