import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import '../web_golden/worker-url.mjs';
import { createBrowserApplication } from '../../web/app/application/browser';
import { validate } from '../../web/app/application/contracts';
import { createDeviceOperations, type RuntimeRelease } from '../../web/app/application/device';
import type { ApplicationOperations } from '../../web/app/application/operations';
import type { PackageInstaller } from '../../web/app/packages/installer';
import type { BlobRepository } from '../../web/app/storage/blobs';
import { openBrowserStore } from '../../web/app/storage/store';
import type { AnalysisProvenance } from '../../web/app/storage/types';
import type { TakeRecovery } from '../../web/app/worker/take-recovery';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
const { window } = new JSDOM('<body><div id="studio-library"></div></body>', { url: 'https://app.test/#analyze' });
Object.assign(globalThis, { window, document: window.document });
// The application and the rail read the page when they load, so they load after it exists.
const page = async () => ({
  ...await import('../../web/app/application/bootstrap'),
  studioLibrary: (await import('../../web/app/studio/studio-library')).studioLibrary,
});

const rows = () => [...window.document.querySelectorAll('.lib-row')].map(row => row.getAttribute('data-session-id'));
async function until(condition: () => boolean, what: string) {
  for (let i = 0; i < 200 && !condition(); i += 1) await new Promise(r => setTimeout(r, 10));
  assert.ok(condition(), what);
}

// Tabs of one origin share IndexedDB and OPFS, and each opens its own channel of the same name.
const files = new Map<string, Blob>();
const blobs: BlobRepository = {
  async put(id, blob) { files.set(id, blob); }, async get(id) { return files.get(id)!; },
  async remove(id) { files.delete(id); }, async keys() { return [...files.keys()]; },
};
const provenance: AnalysisProvenance = { settings: {}, config: { goal_profile: 'feminine' }, profile: { key: 'feminine' }, runtime: { id: 'praat', version: '1' }, models: [] };
const report = validate('AnalysisReport', {
  analysis: {
    audio_info: { duration_seconds: 1, sample_rate: 16000, num_channels: 1, file_path: 'voice.wav' },
    pitch: { mean: 200, median: 200, min: 180, max: 220, std_dev: 10, range: 40, percentage_voiced: 1 },
    formants: {}, harmonicity: { mean_hnr_db: null }, spectral_tilt: null,
  },
  timeline: { duration: 1, pitch_contour: [[0, null]], formant_tracks: [], intensity_contour: [], waveform_samples: [], waveform_sample_rate: 4000 },
  metrics: [],
});

test('a session saved in another tab shows in the Studio library without a reload', async t => {
  const { installApplication, installDevice, studioLibrary } = await page();
  const indexedDB = new IDBFactory();
  const channel = `studio-library-${crypto.randomUUID()}`;
  const options = { indexedDB, blobs, locks: null };
  const studioTab = await openBrowserStore({ ...options, channel: new BroadcastChannel(channel) });
  const otherTab = await openBrowserStore({ ...options, channel: new BroadcastChannel(channel) });
  const unused = async () => { throw new Error('no analysis in this test'); };
  const application = createBrowserApplication({
    store: studioTab, identity: { id: 'praat', version: '1' }, exercises: unused,
    runtime: { analyze: unused, presentReport: unused, cancel() {}, dispose() {} },
  });
  t.after(() => { application.dispose(); studioTab.close(); otherTab.close(); });
  installApplication(application);
  installDevice(createDeviceOperations({
    store: studioTab, packages: {} as PackageInstaller, release: {} as RuntimeRelease,
    watchRuntimeDownload: () => () => {}, takes: {} as TakeRecovery,
  }));

  studioLibrary.init({});
  await until(() => /No recordings yet/.test(window.document.getElementById('studio-library')!.textContent!), 'the empty library loads');

  await otherTab.createJob({ id: 'saved-elsewhere', status: 'queued' }, new Blob(['recording'], { type: 'audio/wav' }), provenance);
  const claim = await otherTab.claimJob('saved-elsewhere', 'other-tab');
  assert.ok(claim);
  await otherTab.completeJob('saved-elsewhere', claim.generation, 'other-tab', {
    id: 'saved-elsewhere', filename: 'voice.wav', label: null, timestamp: '2026-10-11T00:00:00Z', has_audio: true, result: report,
  });
  await until(() => rows().includes('saved-elsewhere'), 'the session saved in the other tab is listed');
});

test('an older library answer arriving last does not replace a newer one', async () => {
  const { installApplication, studioLibrary } = await page();
  const answers: Array<(ids: string[]) => void> = [];
  installApplication({
    listSessions: () => new Promise(resolve => {
      answers.push(ids => resolve({ items: ids.map(id => ({ id, filename: `${id}.wav`, timestamp: '2026-10-11T00:00:00Z' })), errored: [], next_cursor: null }));
    }),
  } as unknown as ApplicationOperations);

  const older = studioLibrary.refresh();
  const newer = studioLibrary.refresh();
  answers[1](['kept', 'new']);
  await newer;
  answers[0](['kept', 'deleted']);
  await older;
  assert.deepEqual(rows(), ['kept', 'new']);
});

test('an analysis that fails in another tab joins Needs attention, and other job changes do not reload the library', async t => {
  const { installApplication, installDevice, studioLibrary } = await page();
  const indexedDB = new IDBFactory();
  const channel = `studio-library-${crypto.randomUUID()}`;
  const options = { indexedDB, blobs, locks: null };
  const studioTab = await openBrowserStore({ ...options, channel: new BroadcastChannel(channel) });
  const otherTab = await openBrowserStore({ ...options, channel: new BroadcastChannel(channel) });
  const unused = async () => { throw new Error('no analysis in this test'); };
  const application = createBrowserApplication({
    store: studioTab, identity: { id: 'praat', version: '1' }, exercises: unused,
    runtime: { analyze: unused, presentReport: unused, cancel() {}, dispose() {} },
  });
  t.after(() => { application.dispose(); studioTab.close(); otherTab.close(); });
  let loads = 0;
  installApplication({ ...application, listSessions() { loads += 1; return application.listSessions(); } });
  installDevice(createDeviceOperations({
    store: studioTab, packages: {} as PackageInstaller, release: {} as RuntimeRelease,
    watchRuntimeDownload: () => () => {}, takes: {} as TakeRecovery,
  }));
  const settle = () => new Promise(r => setTimeout(r, 400));

  studioLibrary.init({});
  await until(() => /No recordings yet/.test(window.document.getElementById('studio-library')!.textContent!), 'the empty library loads');
  await settle();
  assert.equal(loads, 1);

  await otherTab.createJob({ id: 'fails-elsewhere', status: 'queued' }, new Blob(['recording'], { type: 'audio/wav' }), provenance);
  const claim = await otherTab.claimJob('fails-elsewhere', 'other-tab');
  assert.ok(claim);
  await settle();
  assert.equal(loads, 1);

  await otherTab.failJob('fails-elsewhere', claim.generation, 'other-tab', { code: 'ANALYSIS_FAILED', message: 'Analysis failed.' });
  const errored = () => window.document.querySelector('[data-errored-id="fails-elsewhere"]');
  await until(() => !!errored(), 'the failed analysis is listed');
  assert.match(window.document.getElementById('studio-library')!.textContent!, /Needs attention/);
  await settle();
  assert.equal(loads, 2);
});
