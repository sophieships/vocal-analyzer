import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { openBrowserStore } from '../../web/app/storage/store';
import type { BlobRepository } from '../../web/app/storage/blobs';
import type { AnalysisProvenance } from '../../web/app/storage/types';
import { ARCHIVE_LIMITS, sha256 } from '../../web/app/storage/interchange';
import { ApplicationError, validate } from '../../web/app/application/contracts';

class MemoryBlobs implements BlobRepository {
  files = new Map<string, Blob>();
  quota = Infinity;
  async put(id: string, blob: Blob) {
    if (blob.size > this.quota) throw new DOMException('Full', 'QuotaExceededError');
    this.files.set(id, blob);
  }
  async get(id: string) { return this.files.get(id) ?? Promise.reject(new DOMException('Missing', 'NotFoundError')); }
  async remove(id: string) { this.files.delete(id); }
  async keys() { return [...this.files.keys()]; }
}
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
const session = (id: string) => ({ id, filename: 'voice.wav', label: null, timestamp: '2026-09-22T00:00:00Z', has_audio: true, result: report });
async function setup() {
  const blobs = new MemoryBlobs();
  const indexedDB = new IDBFactory();
  let now = 1000;
  const options = { indexedDB, blobs, channel: null, now: () => now };
  const store = await openBrowserStore(options);
  return { store, blobs, options, advance: (delta: number) => { now += delta; } };
}
async function saved(store: Awaited<ReturnType<typeof openBrowserStore>>, id = 'one') {
  await store.createJob({ id, status: 'queued' }, new Blob(['recording'], { type: 'audio/wav' }), provenance);
  const claim = await store.claimJob(id, 'tab-a');
  assert.ok(claim);
  assert.equal(await store.completeJob(id, claim.generation, 'tab-a', session(id)), true);
}

test('save, reload, audio, immutable provenance, and deletion survive database reopen', async () => {
  const { store, options, blobs } = await setup();
  await saved(store);
  store.close();
  const reopened = await openBrowserStore(options);
  assert.deepEqual(await reopened.getSession('one'), session('one'));
  assert.equal(await (await reopened.sessionAudio('one')).text(), 'recording');
  assert.deepEqual((await reopened.getSessionRecord('one')).provenance, provenance);
  await reopened.deleteSession('one');
  assert.equal(blobs.files.size, 0);
  assert.deepEqual(await reopened.listSessions(), []);
  await assert.rejects(reopened.getSession('one'), { code: 'NOT_FOUND' });
  await assert.rejects(reopened.createJob({ id: 'one', status: 'queued' }, new Blob(['new']), provenance), { code: 'SESSION_DELETED' });
  reopened.close();
});

test('two connections claim once, fence old generations, cancel, and prevent deleted completion', async () => {
  const { store, options, advance } = await setup();
  const other = await openBrowserStore(options);
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const [a, b] = await Promise.all([store.claimJob('one', 'a', 100), other.claimJob('one', 'b', 100)]);
  assert.equal(Number(!!a) + Number(!!b), 1);
  const first = a ?? b!;
  advance(101);
  const newer = await other.claimJob('one', 'new');
  assert.ok(newer);
  assert.equal(await store.completeJob('one', first.generation, a ? 'a' : 'b', session('one')), false);
  await store.cancelJob('one');
  assert.equal(await other.completeJob('one', newer.generation, 'new', session('one')), false);
  assert.equal((await other.getJob('one')).error?.code, 'CANCELLED');
  assert.equal(await (await other.jobAudio('one')).text(), 'recording');
  await store.createJob({ id: 'two', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('two', 'a');
  await other.deleteSession('two');
  assert.equal(await store.completeJob('two', claim!.generation, 'a', session('two')), false);
  assert.deepEqual(await store.listSessions(), []);
  store.close(); other.close();
});

test('stale preferences reject, merge per field, and preserve nullable scientific targets', async () => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  const initial = await other.getPreferences();
  await store.patchPreferences({ display: { resonance_unit: 'vtl_cm' }, target_overrides: { f0: { low: 100, high: 200 } } }, initial.revision);
  await assert.rejects(other.patchPreferences({ display: { default_timeline_zoom: 'full' } }, initial.revision), { code: 'PREFERENCES_CONFLICT' });
  const fresh = await other.getPreferences();
  const next = await other.patchPreferences({ display: { default_timeline_zoom: 'full' }, target_overrides: { f0: { low: null } } }, fresh.revision);
  assert.deepEqual(next.value.display, { resonance_unit: 'vtl_cm', default_timeline_zoom: 'full' });
  assert.deepEqual(next.value.target_overrides, { f0: { low: null, high: 200 } });
  await assert.rejects(store.patchPreferences({ target_overrides: { f0: { low: 300 } } }, next.revision), { code: 'PREFERENCES_INVALID' });
  assert.equal((await store.getPreferences()).revision, next.revision);
  store.close(); other.close();
});

test('recovery expires abandoned jobs and staged blobs while keeping live writes and saved audio', async () => {
  const { store, blobs, advance } = await setup();
  await saved(store);
  await store.createJob({ id: 'pending', status: 'queued' }, new Blob(['pending']), provenance);
  await store.claimJob('pending', 'crashed', 100);
  const staged = await store.stageBlob(new Blob(['interrupted']));
  await store.recover();
  assert.ok(blobs.files.has(staged));
  advance(3_600_001);
  await store.recover();
  assert.ok(!blobs.files.has(staged));
  assert.equal((await store.getJob('pending')).error?.code, 'INTERRUPTED');
  assert.equal(await (await store.jobAudio('pending')).text(), 'pending');
  assert.equal(await (await store.sessionAudio('one')).text(), 'recording');
  store.close();
});

test('quota failure never publishes the new job or harms existing recordings', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  blobs.quota = 0;
  await assert.rejects(store.createJob({ id: 'failed', status: 'queued' }, new Blob(['too big']), provenance), { code: 'STORAGE_QUOTA' });
  await assert.rejects(store.getJob('failed'), { code: 'NOT_FOUND' });
  assert.equal(await (await store.sessionAudio('one')).text(), 'recording');
  assert.equal(blobs.files.size, 1);
  store.close();
});

test('archive transfer preserves recording/report/provenance/references/preferences/practice atomically', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 0);
  await source.store.putSetting('speaker-references', [{ embedding: [0.1, 0.2], artifact_sha256: 'a'.repeat(64), preprocessing_id: 'features-v1' }]);
  await source.store.putSetting('practice-records', [{ id: 'practice', score: null }]);
  const archive = await source.store.exportArchive();
  const target = await setup();
  assert.deepEqual(await target.store.importArchive(archive), { imported: 1, skipped: 0 });
  assert.deepEqual(await target.store.getSession('one'), await source.store.getSession('one'));
  assert.deepEqual((await target.store.getSessionRecord('one')).provenance, provenance);
  assert.equal(await (await target.store.sessionAudio('one')).text(), 'recording');
  assert.deepEqual(await target.store.getSetting('speaker-references'), await source.store.getSetting('speaker-references'));
  assert.deepEqual(await target.store.getSetting('practice-records'), [{ id: 'practice', score: null }]);
  assert.deepEqual((await target.store.getPreferences()).value, (await source.store.getPreferences()).value);
  await assert.rejects(target.store.importArchive(archive), { code: 'ARCHIVE_DUPLICATE' });
  assert.deepEqual(await target.store.importArchive(archive, { duplicates: 'skip' }), { imported: 0, skipped: 1 });
  assert.equal(target.blobs.files.size, 1);
  source.store.close(); target.store.close();
});

test('corrupt, truncated, unsupported, and oversized manifests leave no visible imported data', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await source.store.exportArchive();
  const bytes = new Uint8Array(await archive.arrayBuffer());
  bytes[bytes.length - 1] ^= 1;
  const target = await setup();
  for (const invalid of [new Blob([bytes]), archive.slice(0, archive.size - 1), new Blob(['unsupported-format'])]) {
    await assert.rejects(target.store.importArchive(invalid), { code: 'ARCHIVE_INVALID' });
  }
  const header = new Uint8Array(await archive.slice(0, 12).arrayBuffer());
  new DataView(header.buffer).setUint32(8, ARCHIVE_LIMITS.manifestBytes + 1, false);
  await assert.rejects(target.store.importArchive(new Blob([header])), { code: 'ARCHIVE_INVALID' });
  assert.deepEqual(await target.store.listSessions(), []);
  assert.equal((await target.store.getPreferences()).revision, 0);
  assert.equal(target.blobs.files.size, 0);
  source.store.close(); target.store.close();
});

test('import quota exhaustion cleans staged audio and preserves destination preferences', async () => {
  const source = await setup();
  await saved(source.store);
  const target = await setup();
  await target.store.patchPreferences({ display: { resonance_unit: 'dispersion_hz' } }, 0);
  target.blobs.quota = 0;
  await assert.rejects(target.store.importArchive(await source.store.exportArchive()), { code: 'STORAGE_QUOTA' });
  assert.deepEqual(await target.store.listSessions(), []);
  assert.equal((await target.store.getPreferences()).revision, 1);
  source.store.close(); target.store.close();
});

test('model hash validation and deletion preserve saved recordings', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  const model = new Blob(['model']);
  await assert.rejects(store.putModel({ id: 'speaker', version: '1', sha256: '0'.repeat(64) }, model), { code: 'MODEL_CHECKSUM' });
  await store.putModel({ id: 'speaker', version: '1', sha256: await sha256(model) }, model);
  assert.equal(await (await store.getModel('speaker')).blob.text(), 'model');
  await store.deleteModel('speaker');
  assert.equal(blobs.files.size, 1);
  assert.equal(await (await store.sessionAudio('one')).text(), 'recording');
  store.close();
});

test('BroadcastChannel announces changes and authoritative revision rejects stale peer writes', async () => {
  const { store, options } = await setup();
  store.close();
  const name = crypto.randomUUID();
  const a = await openBrowserStore({ ...options, channel: new BroadcastChannel(name) });
  const b = await openBrowserStore({ ...options, channel: new BroadcastChannel(name) });
  const received = new Promise<void>(resolve => b.subscribe(change => { if (change.kind === 'preferences') resolve(); }));
  await a.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 0);
  await received;
  await assert.rejects(b.patchPreferences({ display: { resonance_unit: 'dispersion_hz' } }, 0), ApplicationError);
  a.close(); b.close();
});
