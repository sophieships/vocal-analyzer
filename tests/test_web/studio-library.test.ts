import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import '../web_golden/worker-url.mjs';
import { createBrowserApplication } from '../../web/app/application/browser';
import { comparePair, groupByWeek, latestLink, matchesSearch, passesFilter, rowCaption } from '../../web/app/studio/studio-library-logic';
import { validate } from '../../web/app/application/contracts';
import { createDeviceOperations, type RuntimeRelease } from '../../web/app/application/device';
import type { ApplicationOperations } from '../../web/app/application/operations';
import type { PackageInstaller } from '../../web/app/packages/installer';
import type { BlobRepository } from '../../web/app/storage/blobs';
import { openBrowserStore } from '../../web/app/storage/store';
import type { AnalysisProvenance } from '../../web/app/storage/types';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
const { window } = new JSDOM('<body><div id="studio-library"></div></body>', { url: 'https://app.test/#studio' });
Object.assign(globalThis, { window, document: window.document });
// The application and the library read the page when they load, so they load after it exists.
const page = async () => ({
  ...await import('../../web/app/application/bootstrap'),
  studioLibrary: (await import('../../web/app/studio/studio-library')).studioLibrary,
});

const rows = () => [...window.document.querySelectorAll('.va-row')].map(row => row.getAttribute('data-session-id'));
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
    watchRuntimeDownload: () => () => {}, downloadRuntime: async () => {},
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
    listPracticeRecords: async () => ({ items: [] }),
  } as unknown as ApplicationOperations);

  const older = studioLibrary.refresh();
  const newer = studioLibrary.refresh();
  answers[1](['kept', 'new']);
  await newer;
  answers[0](['kept', 'deleted']);
  await older;
  assert.deepEqual(rows(), ['kept', 'new']);
});

test('an analysis that fails in another tab shows as a Couldn\'t finish row, and other job changes do not reload the library', async t => {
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
    watchRuntimeDownload: () => () => {}, downloadRuntime: async () => {},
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
  assert.equal(errored()!.getAttribute('data-row-state'), 'failed');
  assert.match(errored()!.textContent!, /Couldn't finish/);
  await settle();
  assert.equal(loads, 2);
});

// Week headings: local dates, so the tests read the same in every time zone.
const at = (y: number, m: number, d: number) => new Date(y, m - 1, d, 12).getTime();
const headings = (groups: Array<{ name: string; range: string; items: number[] }>) => groups.map(g => [g.name + ' ' + g.range, g.items.length]);

test('weeks start on Monday, and a week across a month boundary names both months', () => {
  const now = new Date(2026, 10, 4, 9); // Wednesday 4 Nov 2026
  const times = [at(2026, 11, 2), at(2026, 11, 1), at(2026, 10, 26), at(2026, 10, 25), at(2026, 10, 3), at(2026, 9, 30)];
  assert.deepEqual(headings(groupByWeek(times, t => t, now)), [
    ['This week 2–8 Nov', 1],
    ['Last week 26 Oct–1 Nov', 2],
    ['Earlier October', 2],
    ['Earlier September', 1],
  ]);
});

test('across a year boundary the weeks cross into the new year and older months carry their year', () => {
  const now = new Date(2027, 0, 1, 9); // Friday 1 Jan 2027
  const times = [at(2026, 12, 28), at(2026, 12, 21), at(2026, 12, 20), at(2026, 11, 30), at(2027, 1, 1)];
  assert.deepEqual(headings(groupByWeek(times, t => t, now)), [
    ['This week 28 Dec–3 Jan', 2],
    ['Last week 21–27 Dec', 1],
    ['Earlier December 2026', 1],
    ['Earlier November 2026', 1],
  ]);
});

test('an upload with no time yet leads This week, newest first after it', () => {
  const now = new Date(2026, 9, 14, 9); // Wednesday 14 Oct 2026
  const groups = groupByWeek([at(2026, 10, 12), null, at(2026, 10, 13)], t => t, now);
  assert.deepEqual(groups.map(g => [g.name + ' ' + g.range, g.items]), [['This week 12–18 Oct', [null, at(2026, 10, 13), at(2026, 10, 12)]]]);
});

test('the filter splits practice takes from recordings, and All shows both', () => {
  assert.deepEqual([passesFilter(true, 'all'), passesFilter(false, 'all')], [true, true]);
  assert.deepEqual([passesFilter(true, 'practice'), passesFilter(false, 'practice')], [true, false]);
  assert.deepEqual([passesFilter(true, 'recordings'), passesFilter(false, 'recordings')], [false, true]);
});

test('name search matches labels and filenames in any case, and an empty search matches all', () => {
  const take = { label: 'Harbour reading', filename: 'phone-memo-0921.aiff' };
  assert.equal(matchesSearch(take, 'harbour'), true);
  assert.equal(matchesSearch(take, '  MEMO-09 '), true);
  assert.equal(matchesSearch(take, 'week'), false);
  assert.equal(matchesSearch(take, ''), true);
  assert.equal(matchesSearch({ filename: 'realtime-session.wav' }, 'live'), true);
});

test('the Latest link opens the newest recording whatever order the list came in', () => {
  const sessions = [
    { id: 'older', label: 'Intonation Arc', timestamp: new Date(2026, 9, 8, 12).toISOString() },
    { id: 'newest', label: 'Harbour reading', timestamp: new Date(2026, 9, 15, 12).toISOString() },
    { id: 'middle', filename: 'reading-week-6.wav', timestamp: new Date(2026, 9, 12, 12).toISOString() },
  ];
  const link = latestLink(sessions);
  assert.equal(link!.href, '#studio/newest');
  assert.match(link!.text, /^Latest: Harbour reading, 15 Oct/);
  assert.equal(latestLink([]), null);
});

test('a row caption is a sentence, and Compare names the two picks older first', () => {
  const take = { timestamp: new Date(2026, 9, 14, 12).toISOString(), duration_seconds: 65 };
  assert.match(rowCaption(take, true), /^14 Oct( 2026)?, 1:05, practice take$/);
  assert.match(rowCaption(take, false), /^14 Oct( 2026)?, 1:05$/);
  const sessions = [
    { id: 'a', timestamp: new Date(2026, 9, 15, 12).toISOString() },
    { id: 'b', timestamp: new Date(2026, 9, 9, 12).toISOString() },
  ];
  const pair = comparePair(['a', 'b'], sessions);
  assert.deepEqual([pair!.aId, pair!.bId], ['b', 'a']);
  assert.match(pair!.text, /^Compare 9 Oct( 2026)? and 15 Oct( 2026)?$/);
  assert.equal(comparePair(['a'], sessions), null);
  // Two takes on one day are told apart by name, older first.
  const sameDay = [
    { id: 'a', filename: 'evening.wav', timestamp: new Date(2026, 9, 15, 19).toISOString() },
    { id: 'b', filename: 'morning.wav', timestamp: new Date(2026, 9, 15, 8).toISOString() },
  ];
  assert.equal(comparePair(['a', 'b'], sameDay)!.text, 'Compare morning.wav and evening.wav');
});

test('an analyzing row shows the analyzer\'s words, a bar whose fill equals its label and, where the page can stop it, a Cancel', async () => {
  const { jobRow } = await import('../../web/app/list-rows');
  const cancelled: string[] = [];
  const ctx = { picking: false, picks: [], practice: {}, targets: {}, nearMargins: {}, busy: {}, onPick() {} };
  const entry = { filename: 'harbour.wav', status: 'analyzing' as const, progress: 'Measuring resonance', fraction: 0.38, hasJob: true };
  const row = jobRow('job-7', entry, { ...ctx, onCancel: id => { cancelled.push(id); } });
  assert.equal(row.querySelector('.va-row__caption')!.textContent, 'Measuring resonance');
  assert.equal(row.querySelector('.va-row__pct')!.textContent, '38 %');
  assert.equal(row.querySelector<HTMLElement>('.va-row__bar > i')!.style.width, '38%');
  const cancel = row.querySelector('button')!;
  assert.equal(cancel.getAttribute('aria-label'), 'Cancel analyzing harbour.wav');
  cancel.click();
  assert.deepEqual(cancelled, ['job-7']);
  assert.equal(jobRow('job-7', entry, ctx).querySelector('button'), null, 'no Cancel without a way to stop it');
  const waiting = jobRow('job-8', { filename: 'harbour.wav', status: 'queued', hasJob: true }, ctx);
  assert.equal(waiting.querySelector('.va-row__caption')!.textContent, 'Queued');
  assert.equal(waiting.querySelector('.va-row__pct'), null);
});
