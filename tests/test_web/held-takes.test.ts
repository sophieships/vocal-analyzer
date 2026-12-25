import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test, { type TestContext } from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import '../web_golden/worker-url.mjs';
import { analyzeUntilStopped, profileCore } from './browser-application-fixture';
import { memoryLocks } from './web-locks-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import { createDeviceOperations, type RuntimeRelease } from '../../web/app/application/device';
import { recordingFile } from '../../web/app/application/wav';
import type { PackageInstaller } from '../../web/app/packages/installer';
import type { BrowserSpeakerInference } from '../../web/app/inference/speaker';
import type { BlobRepository } from '../../web/app/storage/blobs';
import { openBrowserStore } from '../../web/app/storage/store';
import type { AnalysisProvenance } from '../../web/app/storage/types';
import { heldRecapLock, holdLock } from '../../web/app/shared/web-locks';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const { window } = new JSDOM('<body></body>', { url: 'https://app.test/' });
Object.assign(globalThis, { window, document: window.document, indexedDB: new IDBFactory() });
// Take recovery reads the page and the installed application when it loads, so it loads after the page exists.
const page = async () => ({
  ...(await import('../../web/app/application/bootstrap')),
  ...(await import('../../web/app/take-recovery')),
});

const provenance: AnalysisProvenance = {
  settings: {},
  config: { goal_profile: 'feminine' },
  profile: { key: 'feminine' },
  runtime: { id: 'praat', version: '1' },
  models: [],
};
const threeSeconds = () =>
  recordingFile([new ArrayBuffer(3 * 8000 * 2)], 3 * 8000, 8000, 'realtime-session.wav');
const NOW = Date.parse('2026-10-11T12:00:00Z');

async function until(condition: () => boolean | Promise<boolean>, what: string) {
  for (let i = 0; i < 200 && !(await condition()); i += 1)
    await new Promise((r) => setTimeout(r, 10));
  assert.ok(await condition(), what);
}

async function browser(t: TestContext, locks: LockManager | null) {
  const files = new Map<string, Blob>();
  const blobs: BlobRepository = {
    async put(id, blob) {
      files.set(id, blob);
    },
    async get(id) {
      return files.get(id)!;
    },
    async remove(id) {
      files.delete(id);
    },
    async keys() {
      return [...files.keys()];
    },
  };
  const store = await openBrowserStore({
    indexedDB: new IDBFactory(),
    blobs,
    channel: null,
    locks,
  });
  const unused = async () => {
    throw new Error('not used in this test');
  };
  const application = createBrowserApplication({
    core: profileCore,
    store,
    identity: { id: 'praat', version: '1' },
    editTranscript: unused,
    runtime: {
      // An analysis that runs until the application stops it.
      analyze: analyzeUntilStopped,
      cancel() {},
      dispose() {},
    },
  });
  t.after(() => {
    application.dispose();
    store.close();
  });
  const device = createDeviceOperations({
    store,
    packages: {} as PackageInstaller,
    release: {} as RuntimeRelease,
    speaker: {} as BrowserSpeakerInference,
    locks,
    now: () => NOW,
  });
  const hold = (id: string, createdAt: string, label: string | null = null) =>
    store.createJob(
      { id, status: 'held', kind: 'analyze', label, created_at: createdAt, timestamp: createdAt },
      threeSeconds(),
      provenance
    );
  return { store, files, application, device, hold };
}

test('a held take is offered once no open recap holds it', async (t) => {
  const locks = memoryLocks();
  const { store, device, hold } = await browser(t, locks);
  await hold('abandoned', '2026-10-11T11:58:00.000Z', 'Warm-up');
  await hold('on-recap', '2026-10-11T11:59:00.000Z');
  await store.createJob({ id: 'submitted', status: 'queued' }, threeSeconds(), provenance);
  const releaseRecap = await holdLock(locks, heldRecapLock('on-recap'));

  assert.deepEqual(await device.heldTakes(), [
    {
      id: 'abandoned',
      startedAt: '2026-10-11T11:58:00.000Z',
      label: 'Warm-up',
      durationSeconds: 3,
      recordId: null,
    },
  ]);

  await releaseRecap();
  assert.deepEqual((await device.heldTakes()).map((take) => take.id).sort(), [
    'abandoned',
    'on-recap',
  ]);
});

test('without Web Locks a held take is offered once it is ten minutes old', async (t) => {
  const { device, hold } = await browser(t, null);
  await hold('old', '2026-10-11T11:49:00.000Z');
  await hold('recent', '2026-10-11T11:55:00.000Z');

  assert.deepEqual(
    (await device.heldTakes()).map((take) => take.id),
    ['old']
  );
});

test('Save in take recovery submits the held take and starts its analysis', async (t) => {
  const { installApplication, renderTakeRecovery, heldTake } = await page();
  const { store, application, device } = await browser(t, memoryLocks());
  installApplication(application);
  // Stop in Practice stores the take this way, as a held job.
  const { job_id: id } = await application.finalizeRecording(threeSeconds(), {}, 'hold', 'Warm-up');
  const region = renderTakeRecovery((await device.heldTakes()).map(heldTake))!;
  window.document.body.replaceChildren(region);
  assert.match(
    region.textContent!,
    /^A live take \(Warm-up\) from .+, 0:03 long, was stopped but not saved\./
  );

  [...region.querySelectorAll('button')]
    .find((button) => button.textContent === 'Save and analyze')!
    .click();

  await until(
    async () => (await store.getJob(id)).status === 'analyzing',
    'the saved take is being analyzed'
  );
  await until(() => /The take was saved/.test(region.textContent!), 'the row confirms the save');
  assert.deepEqual(await device.heldTakes(), []);
});

test('Discard in take recovery deletes the held take and its recording', async (t) => {
  const { installApplication, installDevice, renderTakeRecovery, heldTake } = await page();
  const { store, files, application, device } = await browser(t, memoryLocks());
  installApplication(application);
  installDevice(device);
  const { job_id: id } = await application.finalizeRecording(threeSeconds(), {}, 'hold');
  assert.equal(files.size, 1);
  const region = renderTakeRecovery((await device.heldTakes()).map(heldTake))!;
  window.document.body.replaceChildren(region);

  [...region.querySelectorAll('button')]
    .find((button) => button.textContent === 'Discard')!
    .click();
  // Discard shows the undo bar; leaving the page sends the delete.
  assert.equal(files.size, 1);
  window.dispatchEvent(new window.Event('pagehide'));

  await until(() => !region.isConnected, 'the region closes after its only take is discarded');
  await assert.rejects(store.getJob(id), { code: 'NOT_FOUND' });
  assert.equal(files.size, 0);
});

test('Discard in take recovery keeps a take that another tab saved meanwhile', async (t) => {
  const { installApplication, installDevice, renderTakeRecovery, heldTake } = await page();
  const { store, files, application, device } = await browser(t, memoryLocks());
  installApplication(application);
  installDevice(device);
  const { job_id: id } = await application.finalizeRecording(threeSeconds(), {}, 'hold');
  const region = renderTakeRecovery((await device.heldTakes()).map(heldTake))!;
  window.document.body.replaceChildren(region);
  await store.submitHeldJob(id);

  [...region.querySelectorAll('button')]
    .find((button) => button.textContent === 'Discard')!
    .click();
  window.dispatchEvent(new window.Event('pagehide'));

  await until(
    () => /This recording was already saved\./.test(region.textContent!),
    'the row says that the take was saved'
  );
  assert.equal(region.hidden, false);
  assert.equal((await store.getJob(id)).status, 'queued');
  assert.equal(files.size, 1);
});

test('Discard in take recovery removes the notice of a take that another tab discarded', async (t) => {
  const { installApplication, installDevice, renderTakeRecovery, heldTake } = await page();
  const { application, device } = await browser(t, memoryLocks());
  installApplication(application);
  installDevice(device);
  const { job_id: id } = await application.finalizeRecording(threeSeconds(), {}, 'hold');
  const region = renderTakeRecovery((await device.heldTakes()).map(heldTake))!;
  window.document.body.replaceChildren(region);
  await device.discardHeldTake(id);

  [...region.querySelectorAll('button')]
    .find((button) => button.textContent === 'Discard')!
    .click();
  window.dispatchEvent(new window.Event('pagehide'));
  await until(() => !region.isConnected, 'the region closes');
});
