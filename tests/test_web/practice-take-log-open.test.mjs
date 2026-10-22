import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { bootAppShell, installClock } from '../web_golden/app-shell.mjs';
import { bootBodyKey, defaultBootBodies, jsonResponse } from '../web_golden/boot-fetch.mjs';
import { drain } from './practice-registry-fixture.mjs';

// The practice take log opens when the page loads (take recovery lists it) and before every take.
async function bootWithFailingStorage(t) {
  const bodies = defaultBootBodies();
  bodies.exercises = JSON.parse(readFileSync(new URL('../fixtures/web/home_practice/practice_guided_ladder.json', import.meta.url))).fetch.exercises;
  const storage = { available: false, opens: 0 };
  const dom = await bootAppShell({ beforeParse(window) {
    installClock(window, () => 100000);
    window.structuredClone = structuredClone;
    window.EventSource = class { addEventListener() {} close() {} };
    const phone = new window.EventTarget(); phone.matches = false; window.matchMedia = () => phone;
    window.fetch = async input => jsonResponse(bodies[bootBodyKey(typeof input === 'string' ? input : input.url)]);
    const real = window.indexedDB;
    window.indexedDB = {
      open(name, version) {
        if (name === 'vocal-analyzer-practice-takes') storage.opens++;
        if (!storage.available) throw new window.DOMException('blocked', 'InvalidStateError');
        return real.open(name, version);
      },
      deleteDatabase: name => real.deleteDatabase(name), cmp: (a, b) => real.cmp(a, b),
    };
  } });
  t.after(() => dom.window.close());
  await drain();
  const M = dom.window.vaTestModules, hooks = M.practiceTestHooks, started = [];
  dom.window.console.error = () => {}; dom.window.console.warn = () => {};
  M.realtimeClient.create = cb => ({ cb, captureClock: { now: () => 0 }, async start(options) { started.push(options); }, stop() {}, discard() {} });
  M.app.getRealtimeConfig = async () => ({ schema_version: 'realtime-config-v1' });
  M.practice.activate(); await drain();
  const start = async () => { hooks.ui.transportBtn.click(); await drain(); };
  return { hooks, storage, started, start };
}

test('a take log that failed to open is opened again by the next Start', async t => {
  const page = await bootWithFailingStorage(t);
  await page.start();
  assert.equal(page.hooks.ui.status.textContent, 'blocked');
  assert.equal(page.hooks.state.starting, false);
  assert.equal(page.started.length, 0);
  page.storage.available = true;
  await page.start();
  assert.equal(page.started.length, 1);
  assert.equal(page.hooks.state.starting, true);
  assert.equal(page.storage.opens, 3);
});

test('Start refuses a take while the take log cannot be opened', async t => {
  const page = await bootWithFailingStorage(t);
  await page.start(); await page.start();
  assert.equal(page.started.length, 0);
  assert.equal(page.hooks.state.starting, false);
  assert.equal(page.hooks.ui.status.textContent, 'blocked');
  assert.equal(page.storage.opens, 3);
});
