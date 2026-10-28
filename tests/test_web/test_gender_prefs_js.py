"""Node-driven unit tests for the gender-coding preference resolver.

gender-prefs.ts resolves the effective per-surface gender-coding flag from the
per-surface override (preferences.json surface_display) layered over the
global default (config.toml show_classification). Pure + operation-stubbed, so it
runs under Node without jsdom. Skips when node is unavailable.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

MODULES = Path("web/app")
PREFS_JS = MODULES / "prefs.ts"
GENDER_PREFS_JS = MODULES / "gender-prefs.ts"
WORKER_URL_HOOKS = Path(__file__).parents[1] / "web_golden" / "worker-url.mjs"

HARNESS = r"""
const { resolve: resolvePath } = require('path');
const assert = require('assert');
const [prefsPath, genderPath] = process.argv.slice(2);
global.window = { location: { origin: 'http://localhost' } };
const { createStore: makePrefs } = require(resolvePath(prefsPath));
const { createResolver: makeGender, resolve } = require(resolvePath(genderPath));

// resolve(): override wins; inherit follows the global; unknown global -> null.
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
  const operations = {
    getConfig: async () => {
      calls.push({ operation: 'getConfig' });
      return { show_classification: true };
    },
    updateConfig: async (update) => {
      calls.push({ operation: 'updateConfig', update });
      return update;
    },
    getPreferences: async () => prefsDoc,
    patchPreferences: async (update) => {
      calls.push({ operation: 'patchPreferences', update });
      const next = structuredClone(prefsDoc);
      next.surface_display = next.surface_display || {};
      Object.keys(update.surface_display || {}).forEach((surface) => {
        if (update.surface_display[surface] === null) delete next.surface_display[surface];
        else next.surface_display[surface] = Object.assign(
          {}, next.surface_display[surface], update.surface_display[surface]);
      });
      return next;
    },
  };
  const prefs = makePrefs({ operations });
  const G = makeGender({ operations, prefs });

  assert.strictEqual(G.effective('studio'), null, 'nothing loaded -> unknown');
  await G.ready();
  assert.strictEqual(G.globalDefault(), true, 'config loaded');
  assert.strictEqual(G.effective('studio'), false, 'studio pinned off beats global on');
  assert.strictEqual(G.effective('practice'), true, 'practice inherits the global');
  assert.strictEqual(G.overrideMode('studio'), 'off');
  assert.strictEqual(G.overrideMode('practice'), 'inherit');

  // ready() is cached: no duplicate /config requests.
  const configCalls = () =>
    calls.filter((c) => c.operation === 'getConfig').length;
  const before = configCalls();
  await G.ready();
  assert.strictEqual(configCalls(), before, 'ready() shares one config request');

  // setSurface(): pins an exception (optimistic), inherit clears it.
  await G.setSurface('practice', 'off');
  assert.strictEqual(G.effective('practice'), false, 'practice pinned off');
  const patchBodies = calls
    .filter((c) => c.operation === 'patchPreferences')
    .map((c) => c.update);
  assert.deepStrictEqual(patchBodies[patchBodies.length - 1],
    { surface_display: { practice: { gender_coding: 'off' } } });
  await G.setSurface('practice', 'inherit');
  assert.strictEqual(G.effective('practice'), true, 'cleared back to inherit');
  // The inherit reset is per-field, never a null entry-clear (a null would
  // wipe the surface's other stored fields, e.g. Practice's feedback_mode).
  const inheritPatch = calls.filter((c) => c.operation === 'patchPreferences').pop();
  assert.deepStrictEqual(inheritPatch.update,
    { surface_display: { practice: { gender_coding: 'inherit' } } },
    'inherit reset names only gender_coding');

  // setGlobal(): updates config AND resets every surface override to inherit.
  await G.setGlobal(false);
  assert.strictEqual(G.globalDefault(), false, 'global flipped');
  assert.strictEqual(G.effective('studio'), false, 'studio override cleared -> inherits off');
  const putCall = calls.find((c) => c.operation === 'updateConfig');
  assert.deepStrictEqual(putCall.update, { show_classification: false });
  const lastPatch = calls.filter((c) => c.operation === 'patchPreferences').pop();
  assert.deepStrictEqual(lastPatch.update,
    {
      surface_display: {
        studio: { gender_coding: 'inherit' },
        practice: { gender_coding: 'inherit' },
        home: { gender_coding: 'inherit' },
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
  const flakyOperations = {
    ...operations,
    getConfig: async () => {
      configAttempts += 1;
      if (configAttempts === 1) throw new Error('unavailable');
      return { show_classification: false };
    },
  };
  const prefs2 = makePrefs({ operations: flakyOperations });
  const G2 = makeGender({ operations: flakyOperations, prefs: prefs2 });
  await G2.ready();
  assert.strictEqual(G2.effective('practice'), null, 'failed config -> unknown, not guessed');
  await G2.ready();
  assert.strictEqual(G2.effective('practice'), false, 'retry resolved the global');

  // reloadGlobal(): a config changed outside this page (a backup import) reaches every
  // subscriber without a page reload; ready() alone keeps the cached value.
  let importedGlobal = true;
  const importOperations = {
    ...operations,
    getConfig: async () => ({ show_classification: importedGlobal }),
  };
  const G3 = makeGender({ operations: importOperations, prefs: makePrefs({ operations }) });
  await G3.ready();
  let importPings = 0;
  G3.subscribe(() => { importPings += 1; });
  importedGlobal = false;
  await G3.ready();
  assert.strictEqual(G3.globalDefault(), true, 'ready() keeps the cached global');
  const pingsBefore = importPings;
  await G3.reloadGlobal();
  assert.strictEqual(G3.globalDefault(), false, 'reloadGlobal() reads the imported global');
  assert.strictEqual(G3.effective('practice'), false, 'inheriting surfaces follow it');
  assert.ok(importPings > pingsBefore, 'subscribers are notified');

  console.log('OK');
})().catch((e) => {
  console.error((e && e.stack) || e);
  process.exit(1);
});
"""


@pytest.mark.requires_node
def test_gender_prefs_resolver(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        [
            "node",
            "--import",
            "tsx",
            "--import",
            str(WORKER_URL_HOOKS),
            str(harness),
            str(PREFS_JS),
            str(GENDER_PREFS_JS),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (
        f"node harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "OK" in result.stdout
