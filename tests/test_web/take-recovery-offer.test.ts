import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import '../web_golden/worker-url.mjs';
import { createDeviceOperations, type RuntimeRelease } from '../../web/app/application/device';
import { recordingFile } from '../../web/app/application/wav';
import type { PackageInstaller } from '../../web/app/packages/installer';
import type { BrowserSpeakerInference } from '../../web/app/inference/speaker';
import type { TakeRecovery } from '../../web/app/application/take-recovery';
import { context, storage } from './take-context-fixture';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
const { window } = new JSDOM('<body><header></header></body>', { url: 'https://app.test/' });
Object.assign(globalThis, { window, document: window.document, indexedDB: new IDBFactory() });

test('an interrupted Practice take whose log never got its job id and an interrupted recording give exactly two offers', async t => {
  const { installApplication, installDevice } = await import('../../web/app/application/bootstrap');
  const { practiceTakeLog } = await import('../../web/app/practice-take-log');
  const { TakeLog } = await import('../../web/app/storage/takes');
  const { store, app } = await storage(t);
  installApplication(app);
  installDevice(createDeviceOperations({
    store, packages: {} as PackageInstaller, release: {} as RuntimeRelease, watchRuntimeDownload: () => () => {}, downloadRuntime: async () => {}, speaker: {} as BrowserSpeakerInference,
    locks: null, now: () => Date.now() + 11 * 60_000,
  }));
  // Practice logs the take, the worker holds its recording under the take's record id, and the
  // tab closes before the log learns the job id.
  const take = context();
  const log = await practiceTakeLog();
  const writer = await log.open(take, { sampleRate: 8000, maxSamples: 800_000, settings: {}, label: 'Practice — Pitch Glide' }, () => {});
  writer.append(new ArrayBuffer(3 * 8000 * 2));
  await app.finalizeRecording(recordingFile([new ArrayBuffer(3 * 8000 * 2)], 3 * 8000, 8000, 'realtime-session.wav'), {}, 'hold', 'Practice — Pitch Glide', take.record_id);
  await writer.close();
  // A browser-release recording in the same log, whose tab closed while it recorded.
  assert.ok(log instanceof TakeLog);
  const recording = log.begin({ sampleRate: 8000, maxSamples: 800_000, settings: {}, label: null }, () => {});
  recording.append(new ArrayBuffer(2 * 8000 * 2));
  await recording.close();

  await import('../../web/app/take-recovery');
  for (let i = 0; i < 200 && !document.querySelector('[aria-label="Unsaved recordings"]'); i += 1) await new Promise(r => setTimeout(r, 10));
  const region = document.querySelector('[aria-label="Unsaved recordings"]');
  assert.ok(region, 'the unsaved take is offered');
  const rows = [...region.firstElementChild!.children].map(row => row.querySelector('p')!.textContent!);
  assert.equal(rows.length, 2);
  assert.match(rows[0], /^A live take \(Practice — Pitch Glide\) from .+, 0:03 long, was recorded but not saved\.$/);
  assert.match(rows[1], /^A live take from .+, 0:02 long, was recorded but not saved\.$/);
});

test('a take whose record was deleted is offered for Download and Discard only', async () => {
  const { interruptedTake, renderTakeRecovery } = await import('../../web/app/take-recovery');
  const take = interruptedTake({ id: 'gone', startedAt: null, durationSeconds: 3, label: null, savable: true, deleted: true },
    { save: async () => { throw new Error('unused'); } } as unknown as TakeRecovery);
  assert.equal(take.save, null);
  assert.equal(take.description, "A live take, 0:03 long, was found. This take's record was deleted — it can't be saved again.");
  const region = renderTakeRecovery([take])!;
  assert.deepEqual([...region.querySelectorAll('button')].map(button => button.textContent), ['Download', 'Discard']);
});

test('a Save refused because the record was deleted leaves Download and Discard', async () => {
  const { ApplicationError } = await import('../../web/app/application/contracts');
  const { renderTakeRecovery } = await import('../../web/app/take-recovery');
  const region = renderTakeRecovery([{
    description: 'A live take was recorded but not saved.',
    save: async () => { throw new ApplicationError('practice_record_deleted', 'deleted', 409); },
    download: async () => { throw new Error('unused'); },
    discard: async () => {},
  }])!;
  [...region.querySelectorAll('button')].find(button => button.textContent === 'Save and analyze')!.click();
  for (let i = 0; i < 100 && region.querySelectorAll('button').length === 3; i += 1) await new Promise(r => setTimeout(r, 1));
  assert.deepEqual([...region.querySelectorAll('button')].map(button => button.textContent), ['Download', 'Discard']);
});

test('a take started at 00:29 local time reads "12:29 am", as the recording rows write the time', async () => {
  const { interruptedTake } = await import('../../web/app/take-recovery');
  const startedAt = new Date(new Date().getFullYear(), 9, 11, 0, 29).toISOString();
  const take = interruptedTake({ id: 'late', startedAt, durationSeconds: 3, label: null, savable: true, deleted: false },
    {} as unknown as TakeRecovery);
  assert.equal(take.description, 'A live take from 11 Oct, 12:29 am, 0:03 long, was recorded but not saved.');
});
