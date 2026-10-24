"""Node tests for preference storage, optimistic updates, reconciliation and races."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

MODULES = Path("web/app")
PREFS_JS = MODULES / "prefs.ts"
WORKER_URL_HOOKS = Path(__file__).parents[1] / "web_golden" / "worker-url.mjs"

HARNESS = r"""
const { resolve: resolvePath } = require('path');
const assert = require('assert');
const [prefsPath] = process.argv.slice(2);
global.window = { location: { origin: 'http://localhost' } };
const { createStore: makeStore, patchSurfaceDisplays } = require(resolvePath(prefsPath));
const { ApplicationError } = require(resolvePath(prefsPath, '../application/contracts.ts'));

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}
function withMode(mode) {
  return {
    schema_version: 2, target_overrides: {}, layout: {},
    display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'phrase' },
    surface_display: { practice: { feedback_mode: mode } },
  };
}
const silent = { surface_display: { practice: { feedback_mode: 'silent' } } };

(async () => {
  const loaded = {
    schema_version: 2,
    target_overrides: {},
    layout: {},
    display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'phrase' },
  };

  const surfaces = makeStore({ operations: {
    getPreferences: async () => ({ ...loaded, surface_display: {
      practice: { gender_coding: 'off', feedback_mode: 'blind', chant_level: 2 },
      studio: { gender_coding: 'on' },
    } }),
    patchPreferences: async (body) => {
      assert.deepStrictEqual(body, { surface_display: {
        practice: { tour_seen: true, chant_level: 3 }, studio: { gender_coding: 'inherit' },
      } });
      throw new Error('refused');
    },
  } });
  await surfaces.load();
  const patch = patchSurfaceDisplays(surfaces, {
    practice: { tour_seen: true, chant_level: 3 }, studio: { gender_coding: 'inherit' },
  });
  assert.deepStrictEqual(surfaces.get().surface_display, {
    practice: { gender_coding: 'off', feedback_mode: 'blind', chant_level: 3, tour_seen: true },
    studio: { gender_coding: 'inherit' },
  });
  await assert.rejects(patch, /refused/);
  assert.strictEqual(surfaces.get().surface_display.practice.chant_level, 2);
  assert.strictEqual(surfaces.get().surface_display.studio.gender_coding, 'on');

  // load() caches and notifies
  const seen = [];
  const store = makeStore({ operations: { getPreferences: async () => loaded } });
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
    schema_version: 2,
    target_overrides: { pitch: { low: 145, high: 175 } },
    layout: {},
    display: loaded.display,
  };
  const optimistic = {
    schema_version: 2,
    target_overrides: { pitch: { low: 140, high: 170 } },
    layout: {},
    display: loaded.display,
  };
  const notes = [];
  const store2 = makeStore({ operations: { patchPreferences: async () => server } });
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
  const prior = { schema_version: 2, target_overrides: {}, layout: {}, display: loaded.display };
  const store3 = makeStore({
    operations: {
      getPreferences: async () => prior,
      patchPreferences: async () => { throw new Error('bad'); },
    },
    onError: (e) => errs.push(e),
  });
  await store3.load();
  let threw = false;
  try {
    await store3.patch(
      { display: { resonance_unit: 'furlongs' } },
      {
        schema_version: 2,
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

  // load() rejects on a failed operation (no silent default)
  const store4 = makeStore({ operations: {
    getPreferences: async () => { throw new Error('unavailable'); },
  } });
  let loadThrew = false;
  try {
    await store4.load();
  } catch (e) {
    loadThrew = true;
  }
  assert.ok(loadThrew, 'load rejects on failed operation');
  assert.strictEqual(store4.get(), null, 'failed load leaves state unset');

  // load() is idempotent: concurrent/repeat calls share ONE request so the
  // boot surfaces that each await prefs don't multiply GET /preferences.
  let loadCalls = 0;
  const store6 = makeStore({
    operations: { getPreferences: async () => { loadCalls += 1; return loaded; } },
  });
  const p1 = store6.load();
  const p2 = store6.load();
  assert.strictEqual(p1, p2, 'concurrent load() calls share one promise');
  await Promise.all([p1, p2]);
  await store6.load(); // already resolved -> still no new request
  assert.strictEqual(loadCalls, 1, 'load() requests once and caches');

  // A failed load resets the cache so a later call actually retries.
  let retryCalls = 0;
  const store7 = makeStore({
    operations: { getPreferences: async () => {
      retryCalls += 1;
      if (retryCalls === 1) throw new Error('unavailable');
      return loaded;
    } },
  });
  let firstFailed = false;
  try { await store7.load(); } catch (e) { firstFailed = true; }
  assert.ok(firstFailed, 'first load rejects');
  await store7.load();
  assert.strictEqual(retryCalls, 2, 'load() retries after a failed load');
  assert.deepStrictEqual(store7.get(), loaded, 'retry populates state');

  // patch with no optimistic value: no pre-notify, cache jumps straight to server
  const serverOnly = {
    schema_version: 2, target_overrides: {}, layout: {}, display: loaded.display,
  };
  const store5notes = [];
  const store5 = makeStore({ operations: { patchPreferences: async () => serverOnly } });
  store5.subscribe((s) => store5notes.push(s));
  await store5.patch({ display: serverOnly.display });
  assert.strictEqual(store5notes.length, 1, 'no-optimistic patch notifies once (server only)');
  assert.deepStrictEqual(store5.get(), serverOnly, 'no-optimistic patch reconciles');


  // A GET issued before a PATCH but answered after it does not revert the patched state.
  {
    const staleGet = deferred();
    const notes = [];
    const store = makeStore({ operations: {
      getPreferences: () => staleGet.promise,
      patchPreferences: async () => withMode('silent'),
    } });
    store.subscribe((s) => notes.push(s));
    const loading = store.load();
    await store.patch(silent, withMode('silent'));
    staleGet.resolve(withMode('live'));
    assert.deepStrictEqual(
      await loading, withMode('silent'), 'stale load resolves to the patched state',
    );
    assert.deepStrictEqual(store.get(), withMode('silent'), 'stale load keeps the patched state');
    assert.ok(notes.every((s) => s.surface_display.practice.feedback_mode === 'silent'),
      'subscribers never see the stale body');
  }

  // A GET answered while a PATCH is pending keeps the optimistic state on screen; if the
  // PATCH then fails, the store shows the GET body rather than the empty pre-load state.
  {
    const get = deferred();
    const write = deferred();
    const store = makeStore({ operations: {
      getPreferences: () => get.promise,
      patchPreferences: () => write.promise,
    } });
    const loading = store.load();
    const patching = store.patch(silent, withMode('silent'));
    get.resolve(withMode('live'));
    await loading;
    assert.deepStrictEqual(store.get(), withMode('silent'), 'optimistic state survives a load');
    write.reject(new Error('offline'));
    await patching.catch(() => {});
    assert.deepStrictEqual(
      store.get(), withMode('live'), 'failed patch falls back to the loaded body',
    );
  }

  // A pessimistic patch that fails before the load answers does not block the load.
  {
    const get = deferred();
    const store = makeStore({ operations: {
      getPreferences: () => get.promise,
      patchPreferences: async () => { throw new Error('bad'); },
    } });
    const loading = store.load();
    await store.patch({ display: { resonance_unit: 'vtl_cm' } }).catch(() => {});
    get.resolve(withMode('live'));
    await loading;
    assert.deepStrictEqual(store.get(), withMode('live'), 'load after a failed patch applies');
  }

  // reload() reads again and notifies; a reload answered after a later patch is ignored.
  {
    let body = withMode('live');
    let gets = 0;
    const notes = [];
    const store = makeStore({ operations: {
      getPreferences: async () => { gets += 1; return body; },
      patchPreferences: async () => withMode('silent'),
    } });
    await store.load();
    store.subscribe((s) => notes.push(s));
    body = withMode('recap');
    assert.deepStrictEqual(await store.reload(), withMode('recap'), 'reload returns the new body');
    assert.strictEqual(gets, 2, 'reload issues a new request');
    assert.deepStrictEqual(store.get(), withMode('recap'), 'reload replaces the state');
    assert.deepStrictEqual(
      await store.load(), withMode('recap'), 'load returns the reloaded state',
    );
    assert.strictEqual(gets, 2, 'load after reload does not request again');

    const staleReload = deferred();
    const store2 = makeStore({ operations: {
      getPreferences: () => staleReload.promise,
      patchPreferences: async () => withMode('silent'),
    } });
    const reloading = store2.reload();
    await store2.patch(silent);
    staleReload.resolve(withMode('live'));
    await reloading;
    assert.deepStrictEqual(
      store2.get(), withMode('silent'), 'stale reload keeps the patched state',
    );
  }

  // A patch refused with PREFERENCES_CONFLICT reads the preferences again.
  {
    let gets = 0;
    const store = makeStore({ operations: {
      getPreferences: async () => {
        gets += 1;
        return gets === 1 ? withMode('live') : withMode('recap');
      },
      patchPreferences: async () => {
        throw new ApplicationError('PREFERENCES_CONFLICT', 'changed in another tab', 409);
      },
    } });
    await store.load();
    await store.patch({ display: { resonance_unit: 'vtl_cm' } }).catch(() => {});
    await store.load();
    assert.strictEqual(gets, 2, 'a conflict triggers a second read');
    assert.deepStrictEqual(
      store.get(), withMode('recap'), 'the store shows the preferences after the conflict',
    );
  }

  // A second patch made before the first is answered waits for it, so it is sent with the
  // revision the first one wrote, and the first answer does not replace the second's
  // optimistic state on screen.
  {
    const first = deferred();
    const second = deferred();
    const sent = [];
    const notes = [];
    const store = makeStore({ operations: {
      getPreferences: async () => withMode('guide'),
      patchPreferences: (body) => {
        sent.push(body.surface_display.practice.feedback_mode);
        return sent.length === 1 ? first.promise : second.promise;
      },
    } });
    await store.load();
    store.subscribe((s) => notes.push(s.surface_display.practice.feedback_mode));
    const blind = patchSurfaceDisplays(store, { practice: { feedback_mode: 'blind' } });
    const glance = patchSurfaceDisplays(store, { practice: { feedback_mode: 'glance' } });
    await Promise.resolve();
    assert.deepStrictEqual(sent, ['blind'], 'the second patch waits for the first answer');
    first.resolve(withMode('blind'));
    await blind;
    assert.deepStrictEqual(sent, ['blind', 'glance'], 'the second patch is sent after the first');
    assert.deepStrictEqual(
      store.get(), withMode('glance'), 'the first answer keeps the newer optimistic state',
    );
    second.resolve(withMode('glance'));
    await glance;
    assert.deepStrictEqual(store.get(), withMode('glance'));
    assert.deepStrictEqual(
      notes, ['guide', 'blind', 'glance', 'glance'], 'subscribers never go back to blind',
    );
  }

  // When the first of two queued patches fails, the second still goes out, and if it fails
  // too the store shows the preferences from before both.
  {
    const store = makeStore({ operations: {
      getPreferences: async () => withMode('guide'),
      patchPreferences: async () => { throw new Error('offline'); },
    } });
    await store.load();
    const blind = patchSurfaceDisplays(store, { practice: { feedback_mode: 'blind' } });
    const glance = patchSurfaceDisplays(store, { practice: { feedback_mode: 'glance' } });
    await assert.rejects(blind, /offline/);
    assert.deepStrictEqual(store.get(), withMode('glance'), 'a pending write stays on screen');
    await assert.rejects(glance, /offline/);
    assert.deepStrictEqual(store.get(), withMode('guide'), 'both failed: the loaded body');
  }

  // Two quick changes on one page (Blind, then Guide) are both saved. Like the application, the
  // backend refuses a write whose revision is not the one it last answered.
  {
    let revision = 0;
    let stored = withMode('guide');
    const store = makeStore({ operations: {
      getPreferences: async () => stored,
      patchPreferences: async (body) => {
        const expected = revision;
        await new Promise((resolve) => setTimeout(resolve, 5));
        if (revision !== expected) {
          throw new ApplicationError('PREFERENCES_CONFLICT', 'changed in another tab', 409);
        }
        revision += 1;
        stored = withMode(body.surface_display.practice.feedback_mode);
        return stored;
      },
    } });
    await store.load();
    const blind = patchSurfaceDisplays(store, { practice: { feedback_mode: 'blind' } });
    const guide = patchSurfaceDisplays(store, { practice: { feedback_mode: 'guide' } });
    assert.deepStrictEqual(store.get(), withMode('guide'), 'the second change shows at once');
    assert.deepStrictEqual(await blind, withMode('blind'), 'the first change is saved');
    assert.deepStrictEqual(await guide, withMode('guide'), 'the second change is saved after it');
    assert.deepStrictEqual(store.get(), withMode('guide'), 'the store keeps the second change');
    assert.strictEqual(revision, 2, 'both writes were accepted');
  }

  console.log('OK');
})().catch((e) => {
  console.error((e && e.stack) || e);
  process.exit(1);
});
"""


@pytest.mark.requires_node
def test_prefs_store(tmp_path: Path) -> None:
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
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (
        f"node harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "OK" in result.stdout
