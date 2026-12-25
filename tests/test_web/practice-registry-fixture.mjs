import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { bootAppShell, installClock } from '../web_golden/app-shell.mjs';
import { bootBodyKey, defaultBootBodies, jsonResponse } from '../web_golden/boot-fetch.mjs';
import { chooseSetting } from '../web_golden/practice-take-settings.mjs';
import { setHash } from '../web_golden/studio_app_harness.mjs';
import { validate } from '../../web/app/application/contracts.ts';

export const drain = async () => {
  for (let i = 0; i < 20; i++) await new Promise(setImmediate);
};
export const plain = (value) => JSON.parse(JSON.stringify(value));
export function deferred() {
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

export async function storedTake(window, id) {
  const request = (req) =>
    new Promise((resolve, reject) => {
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  const db = await request(window.indexedDB.open('vocal-analyzer-takes', 2));
  try {
    return await request(db.transaction('takes').objectStore('takes').get(id));
  } finally {
    db.close();
  }
}

// Each booted test's expected Practice module errors, checked once every test's teardown has run.
const expectations = [];
// A failure found after the test runner reported the test: the exit status and this line fail the file.
function failAtExit(message) {
  process.exitCode = 1;
  process.stderr.write(`${message}\n`);
}
process.on('exit', () => {
  for (const { test, ids } of expectations) {
    if (ids.length)
      failAtExit(
        `Expected Practice module errors that were not logged: ${test}: ${ids.join(', ')}`
      );
  }
});

// `blockStorage` makes every IndexedDB open throw, as a browser that blocks site storage does.
// `storage` is the IndexedDB of an earlier page, for the same browser loading the page again.
export async function boot(t, locks, { blockStorage = false, storage = null } = {}) {
  const bodies = defaultBootBodies();
  bodies.exercises = JSON.parse(
    readFileSync(new URL('../fixtures/web/surfaces/practice_guided_ladder.json', import.meta.url))
  ).fetch.exercises;
  const clock = { now: 100_000 };
  let phone;
  // Boot on Recordings: Practice builds its surface when its route first shows, after the test has
  // registered its modules; `activate()` opens it.
  const dom = await bootAppShell({
    url: 'http://localhost/index.html#recordings',
    beforeParse(window) {
      installClock(window, () => clock.now);
      if (locks) Object.defineProperty(window.navigator, 'locks', { value: locks });
      if (storage) window.indexedDB = storage;
      if (blockStorage)
        window.indexedDB = {
          open() {
            throw new window.DOMException('blocked', 'SecurityError');
          },
        };
      window.structuredClone = structuredClone;
      window.EventSource = class {
        addEventListener() {}
        close() {}
      };
      phone = new window.EventTarget();
      phone.matches = false;
      window.matchMedia = () => phone;
      window.fetch = async (input) =>
        jsonResponse(bodies[bootBodyKey(typeof input === 'string' ? input : input.url)]);
    },
  });
  t.after(() => dom.window.close());
  await drain();
  const { window } = dom;
  const M = window.vaTestModules;
  const hooks = M.practiceTestHooks;
  const clients = [],
    creates = [],
    deletes = [],
    submits = [];
  const warnings = [],
    errors = [],
    saves = { failNext: false };
  window.console.warn = (...args) => warnings.push(args.map(String).join(' '));
  // A Practice module that stops or loses a colliding save field fails the test, even when the error is
  // logged in teardown or as the process exits, unless the test named that module in expectModuleError()
  // once for each such error. An expected error that is never logged fails the run at exit.
  const expectedModuleErrors = [],
    unexpectedModuleErrors = [];
  expectations.push({ test: t.name, ids: expectedModuleErrors });
  let checked = false;
  window.console.error = (...args) => {
    const line = args.map(String).join(' ');
    errors.push(line);
    const id = /^Practice module (\S+) (?:stopped:|save field)/.exec(line)?.[1];
    if (id === undefined) return;
    const at = expectedModuleErrors.indexOf(id);
    if (at >= 0) expectedModuleErrors.splice(at, 1);
    else if (checked)
      failAtExit(`Unexpected Practice module error after the check: ${t.name}: ${line}`);
    else unexpectedModuleErrors.push(line);
  };
  t.after(() => {
    checked = true;
    assert.deepEqual(unexpectedModuleErrors, [], 'unexpected Practice module errors');
  });
  // The fake server's newest analysis of the take, which it lists as the record's session:
  // a take that stops into a held job makes that job the take's analysis.
  let analysis = null;
  M.realtimeClient.create = (callbacks) => {
    const cb = {
      ...callbacks,
      onStopped: (id, ...rest) => {
        if (id) analysis = id;
        return callbacks.onStopped(id, ...rest);
      },
    };
    const client = {
      cb,
      captureClock: { now: () => clock.capture ?? 0 },
      start: async (options) => {
        client.options = options;
        client.storedAtStart = blockStorage
          ? null
          : await storedTake(window, hooks.state.take.record_id);
      },
      stop() {},
      close() {},
    };
    clients.push(client);
    return client;
  };
  M.app.getRealtimeConfig = async () => ({ schema_version: 'realtime-config-v1' });
  Object.assign(M.application, {
    getCapabilities: async () => ({
      environment: 'http',
      analysis: true,
      live: true,
      cancel: false,
      analysisMaxSeconds: null,
      liveMaxSeconds: 600,
      optional: {},
    }),
    submitHeldJob: async (id) => {
      submits.push(id);
      return { job_id: id };
    },
    hasAnalysis: async () => true,
    jobAudio: async () => ({ url: 'blob:probe', release() {} }),
    deleteSession: async (id) => {
      deletes.push(id);
    },
    // Each adapter validates a create against the contract before it sends it.
    createPracticeRecord: async (body) => {
      validate('PracticeRecordCreate', body);
      creates.push(plain(body));
      if (saves.failNext) {
        saves.failNext = false;
        throw new Error('retry save');
      }
      return { ...body, id: body.record_id, session_id: analysis };
    },
    watchJob: () => ({ close() {} }),
  });
  M.studioLibrary.refresh = () => {};
  const click = async (node) => {
    node.click();
    await drain();
  };
  return {
    window,
    M,
    hooks,
    clients,
    creates,
    deletes,
    submits,
    bodies,
    clock,
    phone,
    click,
    warnings,
    errors,
    saves,
    analysis: () => analysis,
    // Discard the recap's take: Discard, then the Confirm sheet's Discard the take.
    async discard() {
      await click(hooks.ui.discardBtn);
      await click(confirmButton(window, 'Discard the take'));
    },
    expectModuleError(id) {
      expectedModuleErrors.push(id);
    },
    async activate() {
      if (window.location.hash === '#practice') {
        M.practice.activate();
        await drain();
      } else {
        await setHash(window, 'practice');
      }
    },
    chooseMetric: (label) => chooseSetting(window, 'Show', label, click),
    async pick(id) {
      hooks.ui.exerciseSelect.value = id;
      hooks.ui.exerciseSelect.dispatchEvent(new window.Event('change'));
      await drain();
    },
    async start() {
      await click(hooks.ui.transportBtn);
      clients.at(-1).cb.onStarted({});
      await drain();
    },
    // Two voiced frames at 200 Hz (the gate drops the onset frame): a take that heard no voice ends
    // without a recap.
    voice() {
      for (let frame = 0; frame < 2; frame++)
        clients
          .at(-1)
          .cb.onPacket({ frame: { voiced: true, f0_hz: 200, duration_s: 1.0, rms_dbfs: -18 } });
    },
    // Stops the take into held job `id`, giving a take the test sent no voice its two voiced frames.
    async stop(id) {
      if (hooks.take().kind === 'running' && !hooks.state.pitchSamples.length) this.voice();
      clock.now += 5_000;
      await click(hooks.ui.transportBtn);
      clients.at(-1).cb.onStopped(id);
      await drain();
    },
  };
}

// Decision 2: a create with a stored record_id and a different body is refused with 409.
export function conflictingStore(c, { loseFirstResponse = false } = {}) {
  const stored = new Map();
  const take = ({ session_id, id, ...rest }) => JSON.stringify(rest);
  c.M.application.createPracticeRecord = async (body) => {
    c.creates.push(JSON.parse(JSON.stringify(body)));
    const prev = stored.get(body.record_id);
    if (prev && take(prev) !== take(body))
      throw new c.M.ApplicationError('PRACTICE_RECORD_CONFLICT', 'conflict', 409);
    if (!prev) stored.set(body.record_id, { ...body, id: body.record_id });
    if (loseFirstResponse && c.creates.length === 1) throw new Error('response lost');
    return { ...stored.get(body.record_id), session_id: c.analysis() };
  };
  c.M.application.listPracticeRecords = async () => ({ items: [...stored.values()] });
  return stored;
}

// The text of every alert added to the page from now on, read by calling the returned function.
// A screen reader announces an alert when it is added, so each failure should add one.
export function alertsAdded(c) {
  const texts = [];
  const record = (list) =>
    list.forEach((m) =>
      m.addedNodes.forEach((n) => {
        if (n.getAttribute?.('role') === 'alert') texts.push(n.textContent);
      })
    );
  const observer = new c.window.MutationObserver(record);
  observer.observe(c.window.document, { childList: true, subtree: true });
  return () => {
    record(observer.takeRecords());
    return texts;
  };
}

/** Opens the session sheet from the session header and chooses the stage at `index`. */
export async function chooseStage(c, index) {
  await c.click(c.hooks.ui.sessionHeader.open);
  await c.click(c.window.document.querySelectorAll('.va-session-sheet__stage')[index]);
}

/** The open Confirm sheet's button named `label`. */
export function confirmButton(window, label) {
  const button = [...window.document.querySelectorAll('.va-confirm button')].find(
    (node) => node.textContent === label
  );
  if (!button) throw new Error(`no "${label}" in an open Confirm sheet`);
  return button;
}
