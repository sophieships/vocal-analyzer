// Pin and takes saved outside the open Practice page: their microphone is known once their analysis ends.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deskTake, ee, savedTake, snapshot, tagOf } from './practice-chain-fixture.mjs';
import { boot, drain } from './practice-registry-fixture.mjs';
import { holdTimeouts } from '../web_golden/app-shell.mjs';
import { closeTakeSettings, openTakeSettings } from '../web_golden/practice-take-settings.mjs';
import { setHash } from '../web_golden/studio_app_harness.mjs';

const take = (name, hz, day) =>
  savedTake(name, hz, `2026-10-0${day}T10:00:00Z`, { ...ee, session_id: 'job-' + name });

// Practice open with the desk take. `leave` goes to Recordings; `reopen` comes back to Practice with
// `records` saved meanwhile. `running` are the application's running jobs. `later` lets the time to the
// next round pass and gives the number of requests for the running jobs that followed.
async function practice(t, options = {}) {
  const sessions = { 'job-desk': 'desk' };
  const at = await snapshot(t, [deskTake], { inputs: ['desk'], sessions, ...options });
  const { c, control, caption } = at;
  const running = new Set();
  const due = holdTimeouts(c.window, 3000);
  let asked = 0;
  c.M.application.listActiveJobs = async () => {
    asked += 1;
    return { items: [...running].map((id) => ({ id, name: id })) };
  };
  return {
    ...at,
    sessions,
    running,
    requests: () => asked,
    async leave() {
      await closeTakeSettings(c.window, c.click);
      await setHash(c.window, 'recordings');
    },
    async reopen(...records) {
      c.M.application.listPracticeRecords = async () => ({ items: [...records, deskTake] });
      await setHash(c.window, 'practice');
      await openTakeSettings(c.window, c.click);
    },
    async later() {
      const before = asked;
      const rounds = [...due.values()];
      due.clear();
      for (const round of rounds) round();
      await drain();
      return asked - before;
    },
    async pinned() {
      await c.click(control('Pin matching take'));
      return /^Your mark is (\d+) Hz from a saved take on “ee” step 1/.exec(caption())?.[1];
    },
  };
}

// Another page asks now. Until the returned function lets the answer arrive, equal requests share it.
async function askElsewhere({ M }, name) {
  const { [name]: ask } = M.application;
  const answer = await ask();
  let arrive;
  const shared = new Promise((resolve) => (arrive = resolve));
  M.application[name] = () => shared;
  return async () => {
    M.application[name] = ask;
    arrive(answer);
    await drain();
  };
}

test('Pin prefers a newer take of this microphone that was saved while Practice was left', async (t) => {
  const { leave, reopen, sessions, pinned } = await practice(t);
  await leave();
  Object.assign(sessions, { 'job-newer': 'desk', 'job-newest': 'phone' });
  await reopen(take('newest', 1000, 3), take('newer', 1200, 2));
  assert.equal(await pinned(), '1200');
});

test('Pin prefers a recovered take once its analysis ends', async (t) => {
  const closed = (await practice(t)).c;
  await closeTakeSettings(closed.window, closed.click);
  await closed.click(closed.hooks.ui.transportBtn);
  const client = closed.clients.at(-1);
  await client.options.onSetup(tagOf('desk'));
  client.cb.onStarted({});
  await drain();
  for (let i = 0; i < 6; i += 1) {
    closed.clock.now += 100;
    client.cb.onPacket({
      frame: { timestamp_s: i / 10, duration_s: 0.1, voiced: true, f0_hz: 180, rms_dbfs: -20 },
      resonance: { formant_dispersion_hz: 1180 },
    });
  }
  await closed.stop('job-recovered');

  // The page closed before Save, and the browser opens it again.
  const page = await practice(t, { storage: closed.window.indexedDB });
  const { c, doc, running, sessions, later, pinned } = page;
  let recovered;
  Object.assign(c.M.application, {
    submitHeldJob: async (id) => {
      running.add(id);
      return { job_id: id };
    },
    createPracticeRecord: async (body) => {
      recovered = {
        ...body,
        id: body.record_id,
        session_id: 'job-recovered',
        timestamp: '2026-10-02T10:00:00Z',
        dispersion_estimator: deskTake.dispersion_estimator,
      };
      return recovered;
    },
  });
  await closeTakeSettings(c.window, c.click);
  const offer = doc.querySelector('[aria-label="Unsaved recordings"]');
  await c.click(
    [...offer.querySelectorAll('button')].find((node) => node.textContent === 'Save and analyze')
  );
  assert.match(offer.textContent, /The take was saved/);

  await setHash(c.window, 'recordings');
  await page.reopen(recovered);
  await later();
  assert.equal(await pinned(), '1100');
  running.delete('job-recovered');
  sessions['job-recovered'] = 'desk';
  await later();
  assert.equal(await pinned(), '1180');
});

test('Pin uses a take whose analysis ends while Practice reads the saved takes', async (t) => {
  const { c, leave, reopen, sessions, pinned } = await practice(t);
  await leave();
  c.M.application.listActiveJobs = async () => {
    sessions['job-newer'] = 'desk';
    return { items: [] };
  };
  await reopen(take('newest', 1000, 3), take('newer', 1200, 2));
  assert.equal(await pinned(), '1200');
});

test('waiting for an analysis opens no event stream and changes nothing in Recordings', async (t) => {
  const { c, leave, reopen, running, sessions, later, pinned } = await practice(t);
  const { uploadQueue } = c.M;
  const streams = [];
  c.M.application.watchJob = (id) => {
    streams.push(id);
    return { close() {} };
  };
  await leave();
  uploadQueue.adopt('job-followed', 'Resonance target');
  const events = [];
  uploadQueue.subscribe((event) => events.push(event));
  for (const id of ['job-upload', 'job-newer', 'job-followed']) running.add(id);
  await reopen(take('followed', 1000, 3), take('newer', 1200, 2));
  await leave();
  await reopen(take('followed', 1000, 3), take('newer', 1200, 2));
  assert.equal(await later(), 1);
  running.delete('job-newer');
  sessions['job-newer'] = 'desk';
  await later();
  assert.equal(await pinned(), '1200');
  // The page's own job says itself when it ends, and no take has the upload's recording.
  assert.equal(await later(), 0);
  assert.deepEqual(streams, ['job-followed']);
  assert.deepEqual([...uploadQueue.jobs.keys()], ['job-followed']);
  assert.deepEqual(events, []);
});

test('Pin asks for running analyses only while Practice is shown', async (t) => {
  const { c, leave, reopen, running, sessions, later, pinned } = await practice(t);
  await leave();
  running.add('job-newer');
  await reopen(take('newer', 1200, 2));
  await leave();
  assert.equal(await later(), 0);

  // Practice is left while a round waits for its answer, which says that the analysis ended.
  await reopen(take('newer', 1200, 2));
  const { listActiveJobs, listSessions } = c.M.application;
  let answer;
  let read = 0;
  c.M.application.listActiveJobs = () => new Promise((resolve) => (answer = resolve));
  c.M.application.listSessions = () => {
    read += 1;
    return listSessions();
  };
  await later();
  await leave();
  answer({ items: [] });
  await drain();
  assert.equal(read, 0);
  c.M.application.listActiveJobs = listActiveJobs;
  assert.equal(await later(), 0);

  await reopen(take('newer', 1200, 2));
  running.delete('job-newer');
  sessions['job-newer'] = 'desk';
  await later();
  assert.equal(await pinned(), '1200');
});

test('Pin reads the saved takes again when their list was asked for before the analysis ended', async (t) => {
  const { c, leave, reopen, sessions, later, pinned } = await practice(t);
  let finish;
  c.M.application.watchJob = (_id, onEvent) => {
    finish = () => onEvent({ type: 'done' });
    return { close() {} };
  };
  await leave();
  c.M.uploadQueue.adopt('job-newer', 'Resonance target');
  await reopen(take('newer', 1200, 2));
  const arrive = await askElsewhere(c, 'listSessions');
  sessions['job-newer'] = 'desk';
  finish();
  await drain();
  await arrive();
  assert.equal(await pinned(), '1100');
  await later();
  assert.equal(await pinned(), '1200');
});

test('Pin asks again after one answer from before the analysis and one from before its end', async (t) => {
  const { c, leave, reopen, running, sessions, later, pinned } = await practice(t);
  await leave();
  const jobsArrive = await askElsewhere(c, 'listActiveJobs');
  running.add('job-newer');
  await reopen(take('newer', 1200, 2));
  await jobsArrive();
  const sessionsArrive = await askElsewhere(c, 'listSessions');
  running.delete('job-newer');
  sessions['job-newer'] = 'desk';
  await later();
  await sessionsArrive();
  assert.equal(await pinned(), '1100');
  await later();
  assert.equal(await pinned(), '1200');
});

test('an answer to an earlier visit does not end the wait of this one', async (t) => {
  const { c, leave, reopen, running, sessions, later, pinned } = await practice(t);
  const { listActiveJobs } = c.M.application;
  await leave();
  running.add('job-other');
  let arrive;
  c.M.application.listActiveJobs = async () => {
    const jobs = await listActiveJobs();
    await new Promise((resolve) => (arrive = resolve));
    return jobs;
  };
  const other = take('other', 1300, 1);
  await reopen(other);
  await leave();
  c.M.application.listActiveJobs = listActiveJobs;
  running.add('job-newer');
  await reopen(other, take('newer', 1200, 2));
  arrive();
  await drain();
  // One visit asks, whatever the number of visits before it.
  assert.equal(await later(), 1);
  running.delete('job-newer');
  sessions['job-newer'] = 'desk';
  await later();
  assert.equal(await pinned(), '1200');
});

test('Pin keeps waiting when a request fails now and then during a long analysis', async (t) => {
  const { c, leave, reopen, running, sessions, later, pinned } = await practice(t);
  const { listActiveJobs } = c.M.application;
  await leave();
  running.add('job-newer');
  await reopen(take('newer', 1200, 2));
  for (let failures = 0; failures < 3; failures += 1) {
    c.M.application.listActiveJobs = () => Promise.reject(new Error('network'));
    await later();
    c.M.application.listActiveJobs = listActiveJobs;
    await later();
  }
  running.delete('job-newer');
  sessions['job-newer'] = 'desk';
  await later();
  assert.equal(await pinned(), '1200');
});

for (const name of ['listActiveJobs', 'listSessions'])
  test(`a failure of ${name} does not count as an answer that the analysis is gone`, async (t) => {
    const { c, leave, reopen, sessions, later, pinned } = await practice(t);
    const { [name]: ask } = c.M.application;
    await leave();
    await reopen(take('newer', 1200, 2));
    await later();
    c.M.application[name] = () => Promise.reject(new Error('network'));
    await later();
    c.M.application[name] = ask;
    sessions['job-newer'] = 'desk';
    await later();
    assert.equal(await pinned(), '1200');
  });

test('Pin stops asking after requests failed in three rounds in a row', async (t) => {
  const { c, requests, leave, reopen, running, later } = await practice(t);
  await leave();
  running.add('job-newer');
  await reopen(take('newer', 1200, 2));
  const before = requests();
  const { listActiveJobs } = c.M.application;
  c.M.application.listActiveJobs = async () => {
    await listActiveJobs();
    throw new Error('network');
  };
  for (let round = 0; round < 5; round += 1) await later();
  assert.equal(requests() - before, 3);
});

test('Pin waits again for an analysis that failed and that another device runs again', async (t) => {
  const { leave, reopen, running, sessions, later, pinned } = await practice(t);
  await leave();
  await reopen(take('newer', 1200, 2));
  await later();
  running.add('job-newer');
  await later();
  running.delete('job-newer');
  await later();
  sessions['job-newer'] = 'desk';
  await later();
  assert.equal(await pinned(), '1200');
});

test('Pin stops asking for an analysis that is neither running nor saved, or that cannot be read', async (t) => {
  const { leave, reopen, sessions, later } = await practice(t);
  await leave();
  await reopen(take('failed', 1200, 2));
  assert.equal(await later(), 1);
  assert.equal(await later(), 1);
  assert.equal(await later(), 0);

  await leave();
  sessions['job-failed'] = undefined;
  await reopen(take('failed', 1200, 2));
  assert.equal(await later(), 0);
});

test('Pin waits again for an analysis that failed here and that another tab runs again', async (t) => {
  const { c, leave, reopen, running, sessions, later, pinned } = await practice(t);
  let fail;
  c.M.application.watchJob = (_id, onEvent) => {
    fail = () => onEvent({ type: 'error', error: { code: 'ANALYSIS_FAILED', message: '' } });
    return { close() {} };
  };
  await leave();
  c.M.uploadQueue.adopt('job-newer', 'Resonance target');
  fail();
  await reopen(take('newer', 1200, 2));
  await leave();
  running.add('job-newer');
  await reopen(take('newer', 1200, 2));
  running.delete('job-newer');
  sessions['job-newer'] = 'desk';
  await later();
  assert.equal(await pinned(), '1200');
});

test('Pin uses each of two takes when its own analysis ends', async (t) => {
  const { leave, reopen, running, sessions, later, pinned } = await practice(t);
  await leave();
  for (const id of ['job-slow', 'job-newer']) running.add(id);
  await reopen(take('slow', 1300, 3), take('newer', 1200, 2));
  running.delete('job-newer');
  sessions['job-newer'] = 'desk';
  await later();
  assert.equal(await pinned(), '1200');
  running.delete('job-slow');
  sessions['job-slow'] = 'desk';
  await later();
  assert.equal(await pinned(), '1300');
});

test('Pin reads the saved takes when the running analyses do not load', async (t) => {
  const { c, leave, reopen, sessions, pinned } = await practice(t);
  await leave();
  c.M.application.listActiveJobs = () => Promise.reject(new Error('storage is busy'));
  sessions['job-newer'] = 'desk';
  await reopen(take('newer', 1200, 2));
  assert.equal(await pinned(), '1200');
});

test('Pin reads the saved takes again when they did not load', async (t) => {
  const { c, leave, reopen, sessions, later, pinned } = await practice(t);
  await leave();
  const { listSessions } = c.M.application;
  c.M.application.listSessions = () => Promise.reject(new Error('storage is busy'));
  sessions['job-newer'] = 'desk';
  await reopen(take('newer', 1200, 2));
  assert.equal(await pinned(), '1100');
  c.M.application.listSessions = listSessions;
  await later();
  assert.equal(await pinned(), '1200');
});

test('Practice asks for no analysis that Pin does not need', async (t) => {
  const { requests, leave, reopen } = await practice(t);
  const older = { ...take('older', 1200, 2), dispersion_estimator: 'an earlier estimator' };
  await leave();
  await reopen(older);
  assert.equal(requests(), 0, 'the microphone of the desk take is known');

  // The first gauges show pitch alone.
  const c = await boot(t);
  let asked = 0;
  c.M.application.listPracticeRecords = async () => ({ items: [deskTake] });
  c.M.application.listActiveJobs = async () => {
    asked += 1;
    return { items: [] };
  };
  await c.activate();
  assert.equal(asked, 0);
});
