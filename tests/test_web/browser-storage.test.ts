import { invalidPracticeDetails, practiceRecord } from './practice-record-fixture';
import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory, IDBObjectStore } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { openOpfsBlobs } from '../../web/app/storage/blobs';
import type { BlobRepository } from '../../web/app/storage/blobs';
import type { AnalysisProvenance } from '../../web/app/storage/types';
import { ARCHIVE_LIMITS, sha256 } from '../../web/app/storage/interchange';
import { request, transaction } from '../../web/app/storage/database';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import catalogs from '../../web/app/application/catalog.json';
import { createDeviceOperations } from '../../web/app/application/device';
import type { PackageInstaller } from '../../web/app/packages/installer';
import { BrowserSpeakerHistory } from '../../web/app/inference/speaker-history';
import type { TakeRecovery } from '../../web/app/worker/live-capture';

class MemoryBlobs implements BlobRepository {
  files = new Map<string, Blob>();
  quota = Infinity;
  async put(id: string, blob: Blob) {
    if (blob.size > this.quota) throw new DOMException('Full', 'QuotaExceededError');
    this.files.set(id, new Blob([blob]));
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
// A job's provenance carries the config and preferences a retry analyzes with.
const jobProvenance: AnalysisProvenance = { ...provenance, config: catalogs.config, profile: { key: 'feminine', preferences: { schema_version: 2 } } };
const session = (id: string) => ({ id, filename: 'voice.wav', label: null, timestamp: '2026-09-22T00:00:00Z', has_audio: true, result: report });
async function setup() {
  const blobs = new MemoryBlobs();
  const indexedDB = new IDBFactory();
  let now = 1000;
  const options = { indexedDB, blobs, channel: null, locks: memoryLocks(), now: () => now };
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
  assert.equal((await reopened.sessionAudio('one')).type, 'audio/wav');
  assert.deepEqual((await reopened.getSessionRecord('one')).provenance, provenance);
  await reopened.deleteSession('one');
  assert.equal(blobs.files.size, 0);
  assert.deepEqual(await reopened.listSessionSummaries(), []);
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
  await first.release();
  advance(101);
  const newer = await other.claimJob('one', 'new');
  assert.ok(newer);
  assert.equal(await store.completeJob('one', first.generation, a ? 'a' : 'b', session('one')), false);
  await store.cancelJob('one');
  assert.equal(await other.completeJob('one', newer.generation, 'new', session('one')), false);
  assert.equal((await other.getJob('one')).error?.code, 'CANCELLED');
  await newer.release();
  await other.retryJob('one');
  assert.equal((await other.getJob('one')).status, 'queued');
  assert.equal((await other.listJobs()).length, 1);
  const retried = await store.claimJob('one', 'retry');
  assert.ok(retried!.generation > newer.generation);
  await store.cancelJob('one');
  assert.equal(await (await other.jobAudio('one')).text(), 'recording');
  await store.createJob({ id: 'two', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('two', 'a');
  await other.deleteSession('two');
  assert.equal(await store.completeJob('two', claim!.generation, 'a', session('two')), false);
  assert.deepEqual(await store.listSessionSummaries(), []);
  store.close(); other.close();
});

test('a claim whose lease lapsed without a takeover still renews and completes', async () => {
  const { store, advance } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('one', 'hidden-tab', 100);
  advance(10_000);
  assert.equal(await store.renewClaim('one', claim!.generation, 'hidden-tab', 100), true);
  advance(10_000);
  assert.equal(await store.completeJob('one', claim!.generation, 'hidden-tab', session('one')), true);
  assert.equal((await store.getJob('one')).status, 'done');
  assert.deepEqual(await store.getSession('one'), session('one'));
  store.close();
});

test('a claim whose tab still holds its lock survives another tab opening after the lease lapsed', async () => {
  const { store, options, advance } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('one', 'hidden-tab', 100);
  advance(10_000);
  const other = await openBrowserStore(options);
  assert.equal((await other.getJob('one')).status, 'analyzing');
  assert.equal(await other.claimJob('one', 'other-tab'), null);
  assert.equal(await store.completeJob('one', claim!.generation, 'hidden-tab', session('one')), true);
  await claim!.release();
  assert.deepEqual(await other.getSession('one'), session('one'));
  store.close(); other.close();
});

test('a claim whose lock was released without completing is interrupted when another tab opens', async () => {
  const { store, options, advance } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  await (await store.claimJob('one', 'closed-tab', 100))!.release();
  advance(10_000);
  const other = await openBrowserStore(options);
  assert.equal((await other.getJob('one')).error?.code, 'INTERRUPTED');
  store.close(); other.close();
});

test('the recording read error propagates when the failed claim cannot be recorded', async t => {
  const errors = t.mock.method(console, 'error', () => {});
  const { store, blobs } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  blobs.files.delete((await store.getJobRecord('one')).audioId);
  const saveFailure = new Error('database closed');
  store.failJob = async () => { throw saveFailure; };
  await assert.rejects(store.claimJob('one', 'tab-a'), { code: 'RECORDING_UNREADABLE' });
  assert.equal(errors.mock.calls[0]?.arguments[1], saveFailure);
  store.close();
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
  assert.deepEqual(next.value.target_overrides, { f0: { low: null } });
  await assert.rejects(store.patchPreferences({ target_overrides: { f0: { low: 300, high: 200 } } }, next.revision), { code: 'PREFERENCES_INVALID' });
  assert.equal((await store.getPreferences()).revision, next.revision);
  store.close(); other.close();
});

test('recovery expires abandoned jobs and staged blobs while keeping live writes and saved audio', async () => {
  const { store, blobs, advance } = await setup();
  await saved(store);
  await store.createJob({ id: 'pending', status: 'queued' }, new Blob(['pending']), provenance);
  await (await store.claimJob('pending', 'crashed', 100))!.release();
  const staged = await store.stageBlob(new Blob(['interrupted']));
  await store.recover();
  assert.ok(blobs.files.has(staged));
  advance(3_600_001);
  await store.recover();
  assert.ok(!blobs.files.has(staged));
  assert.equal((await store.all('staging')).length, 0);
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
  await target.store.recover();
  assert.equal(target.blobs.files.size, 1);
  source.store.close(); target.store.close();
});

test('a full backup restores recordings that have no saved session: failed, cancelled, queued and held', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.createJob({ id: 'failed', status: 'queued', filename: 'failed.wav' }, new Blob(['failed audio'], { type: 'audio/wav' }), jobProvenance);
  const claim = await source.store.claimJob('failed', 'tab-a');
  assert.ok(claim);
  // The browser application records an error without details as `details: undefined`.
  await source.store.failJob('failed', claim.generation, 'tab-a', { code: 'DECODE', message: 'The file could not be decoded.', details: undefined });
  await source.store.createJob({ id: 'cancelled', status: 'queued' }, new Blob(['cancelled audio'], { type: 'audio/webm' }), jobProvenance);
  await source.store.cancelJob('cancelled');
  await source.store.createJob({ id: 'queued', status: 'queued' }, new Blob(['queued audio'], { type: 'audio/wav' }), jobProvenance);
  await source.store.createJob({ id: 'held', status: 'held', label: 'Practice take' }, new Blob(['held audio'], { type: 'audio/wav' }), jobProvenance);
  const archive = await source.store.exportArchive();

  const target = await setup();
  assert.deepEqual(await target.store.importArchive(archive), { imported: 5, skipped: 0 });
  // Every restored job is an error that Studio lists with Retry; one that was not analyzed says so.
  assert.deepEqual((await target.store.listJobs()).map(job => [job.id, job.status, job.error?.code ?? null]).sort(), [
    ['cancelled', 'error', 'CANCELLED'],
    ['failed', 'error', 'DECODE'],
    ['held', 'error', 'NOT_ANALYZED'],
    ['queued', 'error', 'NOT_ANALYZED'],
  ]);
  assert.equal(await (await target.store.jobAudio('failed')).text(), 'failed audio');
  assert.equal((await target.store.jobAudio('cancelled')).type, 'audio/webm');
  assert.equal(await (await target.store.jobAudio('held')).text(), 'held audio');
  assert.deepEqual((await target.store.getJobRecord('failed')).provenance, jobProvenance);
  // The restored failed recording can be analyzed again.
  await target.store.retryJob('failed');
  const retried = await target.store.claimJob('failed', 'tab-b');
  assert.ok(retried);
  assert.equal(await retried.audio.text(), 'failed audio');
  await retried.release();
  // One file per recording: the saved session's and the four jobs'.
  await target.store.recover();
  assert.equal(target.blobs.files.size, 5);

  await assert.rejects(target.store.importArchive(archive), { code: 'ARCHIVE_DUPLICATE' });
  assert.deepEqual(await target.store.importArchive(archive, { duplicates: 'skip' }), { imported: 0, skipped: 5 });
  source.store.close(); target.store.close();
});

test('a deleted failed recording is not restored by import, and a selective export leaves out recordings without a session', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.createJob({ id: 'failed', status: 'queued' }, new Blob(['failed audio'], { type: 'audio/wav' }), jobProvenance);
  await source.store.cancelJob('failed');
  const archive = await source.store.exportArchive();
  const selective = await setup();
  assert.deepEqual(await selective.store.importArchive(await source.store.exportArchive(['one'])), { imported: 1, skipped: 0 });
  assert.deepEqual(await selective.store.listJobs(), []);
  const target = await setup();
  assert.deepEqual(await target.store.importArchive(archive), { imported: 2, skipped: 0 });
  await target.store.deleteSession('failed');
  await target.store.deleteSession('one');
  await assert.rejects(target.store.importArchive(archive), { code: 'SESSION_DELETED' });
  assert.deepEqual(await target.store.importArchive(archive, { duplicates: 'skip' }), { imported: 0, skipped: 2 });
  assert.deepEqual(await target.store.listJobs(), []);
  source.store.close(); selective.store.close(); target.store.close();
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
  assert.deepEqual(await target.store.listSessionSummaries(), []);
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
  assert.deepEqual(await target.store.listSessionSummaries(), []);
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

test('practice records use independent transactional keys across tabs and survive backup', async () => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  const record = {
    id: 'practice-one', timestamp: '2026-09-22T00:00:00Z', duration_seconds: 5,
    median_pitch_hz: 200, percent_in_target: null, target_low: null, target_high: null,
    feedback_mode: 'guide', self_rating: null, session_id: null, plan_id: null, exercise_id: null,
    stage_kind: null, exercise: null, exercise_adherence: null, median_dispersion_hz: null,
    dispersion_estimator: null, retention_dropped_count: 0,
  };
  await Promise.all([
    store.createPracticeRecord(validate('PracticeRecord', record)),
    other.createPracticeRecord(validate('PracticeRecord', { ...record, id: 'practice-two' })),
  ]);
  assert.equal((await store.listPracticeRecords()).length, 2);
  const target = await setup();
  await target.store.importArchive(await store.exportArchive());
  assert.deepEqual(await target.store.listPracticeRecords(), await store.listPracticeRecords());
  await other.deletePracticeRecord('practice-one');
  assert.deepEqual((await store.listPracticeRecords()).map(row => row.id), ['practice-two']);
  store.close(); other.close(); target.store.close();
});

test('a deleted practice record or speaker reference stays deleted when any backup is imported', async () => {
  const practice = (id: string) => validate('PracticeRecord', {
    id, timestamp: '2026-09-22T00:00:00Z', duration_seconds: 5,
    median_pitch_hz: 200, percent_in_target: null, target_low: null, target_high: null,
    feedback_mode: 'guide', self_rating: null, session_id: null, plan_id: null, exercise_id: null,
    stage_kind: null, exercise: null, exercise_adherence: null, median_dispersion_hz: null,
    dispersion_estimator: null, retention_dropped_count: 0,
  });
  const reference = (name: string) => ({ name, created_at: `2026-09-22T00:00:0${name.length}Z`, source_sha256: name, speaker: { embedding: [name.length] } });
  const source = await setup();
  for (const id of ['kept', 'deleted']) await source.store.createPracticeRecord(practice(id));
  await source.store.putSetting('speaker-references', [reference('me'), reference('old')]);
  const older = await source.store.exportArchive();
  const target = await setup();
  await target.store.importArchive(older);
  const history = new BrowserSpeakerHistory(target.store, null as never);
  await target.store.deletePracticeRecord('deleted');
  await history.deleteReference('old');

  await target.store.importArchive(older, { duplicates: 'skip' });
  assert.deepEqual((await target.store.listPracticeRecords()).map(row => row.id), ['kept']);
  assert.deepEqual((await history.listReferences()).references.map(row => row.name), ['me']);

  // The source device never deleted them, so its newer backup still has them next to new items.
  await source.store.createPracticeRecord(practice('new'));
  await source.store.updateSetting<unknown[]>('speaker-references', rows => [...rows ?? [], reference('added')]);
  await target.store.importArchive(await source.store.exportArchive(), { duplicates: 'skip' });
  assert.deepEqual((await target.store.listPracticeRecords()).map(row => row.id).sort(), ['kept', 'new']);
  assert.deepEqual((await history.listReferences()).references.map(row => row.name), ['me', 'added']);

  // A reference enrolled at another time under a deleted name is a different item and is imported.
  const other = await setup();
  await other.store.putSetting('speaker-references', [{ ...reference('old'), created_at: '2026-09-23T00:00:00Z' }]);
  await target.store.importArchive(await other.store.exportArchive(), { duplicates: 'skip' });
  assert.deepEqual((await history.listReferences()).references.map(row => [row.name, row.created_at]).at(-1), ['old', '2026-09-23T00:00:00Z']);
  source.store.close(); target.store.close(); other.store.close();
});

async function rewriteArchive(blob: Blob, change: (manifest: any) => void,
  encode: (manifest: any) => string = JSON.stringify): Promise<Blob> {
  const size = new DataView(await blob.slice(8, 12).arrayBuffer()).getUint32(0, false);
  const envelope = JSON.parse(await blob.slice(12, 12 + size).text());
  const manifest = JSON.parse(envelope.body);
  change(manifest);
  const body = encode(manifest);
  const next = new Blob([JSON.stringify({ body, sha256: await sha256(new Blob([body])) })]);
  const length = new Uint8Array(4);
  new DataView(length.buffer).setUint32(0, next.size, false);
  return new Blob(['VABAK001', length, next, blob.slice(12 + size)]);
}

test('shared imported audio stays readable until its final recording is deleted', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await rewriteArchive(await source.store.exportArchive(), manifest => {
    manifest.sessions.push({ ...manifest.sessions[0], session: { ...manifest.sessions[0].session, id: 'shared' } });
  });
  const target = await setup();
  await target.store.importArchive(archive);
  await target.store.deleteSession('one');
  assert.equal(await (await target.store.sessionAudio('shared')).text(), 'recording');
  assert.equal(target.blobs.files.size, 1);
  await target.store.deleteSession('shared');
  assert.equal(target.blobs.files.size, 0);
  assert.equal((await target.store.all('staging')).length, 0);
  source.store.close(); target.store.close();
});

test('garbage collection preserves a new write registered after its file inventory', async () => {
  const { store, blobs } = await setup();
  const keys = blobs.keys.bind(blobs);
  let active = '';
  blobs.keys = async () => {
    const snapshot = await keys();
    blobs.keys = keys;
    active = await store.stageBlob(new Blob(['concurrent write']));
    return snapshot;
  };
  await store.collectGarbage();
  assert.ok(blobs.files.has(active));
  assert.equal((await store.all('staging')).length, 1);
  store.close();
});

test('unsupported manifest versions and invalid practice metadata fail before staging', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await source.store.exportArchive();
  const target = await setup();
  for (const change of [
    (manifest: any) => { manifest.version = 999; },
    (manifest: any) => { manifest.preferences.target_overrides = { f0: { low: 300, high: 100 } }; },
    (manifest: any) => { manifest.preferences.layout = { home: [{ id: 'bad', type: 'unknown' }] }; },
    (manifest: any) => { manifest.preferences.display = { resonance_unit: 'invalid' }; },
    (manifest: any) => { manifest.settings.push({ key: 'practice-record:invalid', value: { id: 'other' } }); },
    (manifest: any) => { manifest.sessions[0].audioId = 'missing'; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'job', status: 'error' }, audioId: 'missing', audioType: 'audio/wav', provenance: jobProvenance, sessionId: 'job' }]; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'job', status: 'done' }, audioId: manifest.artifacts[0].id, audioType: 'audio/wav', provenance: jobProvenance, sessionId: 'job' }]; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'one', status: 'error' }, audioId: manifest.artifacts[0].id, audioType: 'audio/wav', provenance: jobProvenance, sessionId: 'one' }]; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'job', status: 'error' }, audioId: manifest.artifacts[0].id, audioType: 'audio/wav', provenance: jobProvenance, sessionId: 'other' }]; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'job', status: 'error' }, audioId: manifest.artifacts[0].id, audioType: 'audio/wav', provenance, sessionId: 'job' }]; },
  ]) {
    await assert.rejects(target.store.importArchive(await rewriteArchive(archive, change)), ApplicationError);
    assert.equal(target.blobs.files.size, 0);
    assert.deepEqual(await target.store.listSessionSummaries(), []);
  }
  source.store.close(); target.store.close();
});

test('version-one metadata upgrades without losing saved recordings or preferences', async () => {
  const indexedDB = new IDBFactory();
  const blobs = new MemoryBlobs();
  await blobs.put('audio', new Blob(['older audio']));
  const legacy = indexedDB.open('vocal-analyzer', 1);
  legacy.onupgradeneeded = () => {
    for (const name of ['sessions', 'jobs', 'tombstones', 'preferences', 'settings', 'models', 'staging']) legacy.result.createObjectStore(name);
    legacy.transaction!.objectStore('sessions').put({ session: session('one'), audioId: 'audio', provenance }, 'one');
    legacy.transaction!.objectStore('preferences').put({ revision: 3, value: { schema_version: 2 } }, 'current');
  };
  await new Promise<void>((resolve, reject) => {
    legacy.onsuccess = () => { legacy.result.close(); resolve(); };
    legacy.onerror = () => reject(legacy.error);
  });
  const store = await openBrowserStore({ indexedDB, blobs, channel: null, locks: memoryLocks() });
  assert.equal(store.database.version, 3);
  assert.equal((await store.getSessionRecord('one')).audioType, '');
  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary.id), ['one']);
  assert.equal(await (await store.sessionAudio('one')).text(), 'older audio');
  assert.equal((await store.getPreferences()).revision, 3);
  store.close();
});

const headlinedSession = (id: string, timestamp: string, f0: number) => ({
  id, filename: `${id}.wav`, label: null, timestamp, has_audio: true,
  result: validate('AnalysisReport', {
    ...report,
    method_versions: { f0: 'praat-1' },
    metrics: [
      { key: 'f0', label: 'Pitch', category: 'primary', value: f0 },
      { key: 'formant_dispersion', label: 'Resonance', category: 'primary', value: 1100 },
      { key: 'pitch_expressiveness', label: 'Expressiveness', category: 'secondary', value: null },
      { key: 'hnr', label: 'Clarity', category: 'secondary', value: 18 },
    ],
  }),
});
const listedSummary = (id: string, timestamp: string, f0: number) => ({
  id, filename: `${id}.wav`, label: null, timestamp, has_audio: true, duration_seconds: 1,
  headlines: { f0, formant_dispersion: 1100 }, method_versions: { f0: 'praat-1' },
});

test('version-two databases gain a summary for every saved session', async () => {
  const indexedDB = new IDBFactory();
  const legacy = indexedDB.open('vocal-analyzer', 2);
  legacy.onupgradeneeded = () => {
    for (const name of ['sessions', 'jobs', 'tombstones', 'preferences', 'settings', 'models', 'staging']) legacy.result.createObjectStore(name);
    const sessions = legacy.transaction!.objectStore('sessions');
    sessions.put({ session: headlinedSession('early', '2026-09-20T00:00:00Z', 180), audioId: null, audioType: null, provenance }, 'early');
    sessions.put({ session: headlinedSession('late', '2026-09-21T00:00:00Z', 210), audioId: null, audioType: null, provenance }, 'late');
  };
  await new Promise<void>((resolve, reject) => {
    legacy.onsuccess = () => { legacy.result.close(); resolve(); };
    legacy.onerror = () => reject(legacy.error);
  });
  const store = await openBrowserStore({ indexedDB, blobs: new MemoryBlobs(), channel: null, locks: memoryLocks() });
  assert.equal(store.database.version, 3);
  const summaries = await store.listSessionSummaries();
  assert.deepEqual(summaries.map(row => row.summary), [
    listedSummary('late', '2026-09-21T00:00:00Z', 210),
    listedSummary('early', '2026-09-20T00:00:00Z', 180),
  ]);
  assert.equal(summaries[0].analysis.pitch.median, 200);
  store.close();
});

test('a version-two row that cannot be summarised does not block the upgrade and stays listed', async () => {
  const indexedDB = new IDBFactory();
  const legacy = indexedDB.open('vocal-analyzer', 2);
  legacy.onupgradeneeded = () => {
    for (const name of ['sessions', 'jobs', 'tombstones', 'preferences', 'settings', 'models', 'staging']) legacy.result.createObjectStore(name);
    const sessions = legacy.transaction!.objectStore('sessions');
    sessions.put({ session: headlinedSession('good', '2026-09-21T00:00:00Z', 210), audioId: null, audioType: null, provenance }, 'good');
    sessions.put({ session: { id: 'broken', filename: 'broken.wav', label: 'Warm-up', timestamp: '2026-09-20T00:00:00Z' }, audioId: null, audioType: null, provenance }, 'broken');
  };
  await new Promise<void>((resolve, reject) => {
    legacy.onsuccess = () => { legacy.result.close(); resolve(); };
    legacy.onerror = () => reject(legacy.error);
  });
  const store = await openBrowserStore({ indexedDB, blobs: new MemoryBlobs(), channel: null, locks: memoryLocks() });
  assert.equal(store.database.version, 3);
  const written = await transaction(store.database, ['session_summaries'], 'readonly', async tx => request(tx.objectStore('session_summaries').getAllKeys()));
  assert.deepEqual(written, ['good']);
  const summaries = await store.listSessionSummaries();
  assert.deepEqual(summaries.map(row => row.summary), [
    listedSummary('good', '2026-09-21T00:00:00Z', 210),
    { id: 'broken', filename: 'broken.wav', label: 'Warm-up', timestamp: '2026-09-20T00:00:00Z' },
  ]);
  assert.equal(summaries[0].analysis!.pitch.median, 200);
  assert.equal(summaries[1].analysis, null);
  await assert.rejects(store.getSession('broken'), { code: 'CONTRACT_INVALID' });
  store.close();
});

for (const version of [1, 2]) {
  test(`a null session row in a version-${version} database does not block startup and stays listed for deletion`, async () => {
    const indexedDB = new IDBFactory();
    const legacy = indexedDB.open('vocal-analyzer', version);
    legacy.onupgradeneeded = () => {
      for (const name of ['sessions', 'jobs', 'tombstones', 'preferences', 'settings', 'models', 'staging']) legacy.result.createObjectStore(name);
      const sessions = legacy.transaction!.objectStore('sessions');
      sessions.put({ session: headlinedSession('good', '2026-09-21T00:00:00Z', 210), audioId: null, audioType: null, provenance }, 'good');
      sessions.put(null, 'empty');
    };
    await new Promise<void>((resolve, reject) => {
      legacy.onsuccess = () => { legacy.result.close(); resolve(); };
      legacy.onerror = () => reject(legacy.error);
    });
    const store = await openBrowserStore({ indexedDB, blobs: new MemoryBlobs(), channel: null, locks: memoryLocks() });
    assert.equal(store.database.version, 3);
    assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary), [
      listedSummary('good', '2026-09-21T00:00:00Z', 210),
      { id: 'empty', filename: null, label: null, timestamp: '' },
    ]);
    await store.deleteSession('empty');
    assert.deepEqual(await store.listSessionIds(), ['good']);
    store.close();
  });
}

test('a summary repair that fails for lack of space still lists every session and is retried on the next list', async t => {
  const { store } = await setup();
  for (const [id, f0] of [['older', 180], ['newer', 190]] as const) {
    await store.createJob({ id, status: 'queued' }, new Blob(['recording']), provenance);
    const claim = await store.claimJob(id, 'tab-a');
    assert.ok(claim);
    await store.completeJob(id, claim.generation, 'tab-a', headlinedSession(id, '2026-09-22T00:00:00Z', f0));
  }
  await transaction(store.database, ['session_summaries'], 'readwrite', async tx => {
    const summaries = tx.objectStore('session_summaries');
    const older = await request(summaries.get('older'));
    await request(summaries.put({ ...older, summary: { ...older.summary, headlines: { f0: 1 } }, headlineKeys: ['f0'] }, 'older'));
  });
  const put = t.mock.method(IDBObjectStore.prototype, 'put', function (this: IDBObjectStore, ...args: Parameters<IDBObjectStore['put']>) {
    if (this.name === 'session_summaries') throw new DOMException('Full', 'QuotaExceededError');
    return put.mock.original.apply(this, args);
  });
  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary), [
    listedSummary('newer', '2026-09-22T00:00:00Z', 190),
    listedSummary('older', '2026-09-22T00:00:00Z', 180),
  ]);
  const kept = await transaction(store.database, ['session_summaries'], 'readonly', async tx => request(tx.objectStore('session_summaries').get('older')));
  assert.deepEqual(kept.headlineKeys, ['f0']);
  put.mock.restore();
  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary.id), ['newer', 'older']);
  const repaired = await transaction(store.database, ['session_summaries'], 'readonly', async tx => request(tx.objectStore('session_summaries').get('older')));
  assert.deepEqual(repaired.summary, listedSummary('older', '2026-09-22T00:00:00Z', 180));
  store.close();
});

test('a null job row does not block startup, recovery, the job list, new recordings, deletion or import', async () => {
  const { store, options, advance } = await setup();
  await saved(store, 'one');
  await store.createJob({ id: 'held', status: 'held' }, new Blob(['held recording']), jobProvenance);
  await store.createJob({ id: 'busy', status: 'queued' }, new Blob(['busy recording']), jobProvenance);
  await (await store.claimJob('busy', 'closed-tab', 100))!.release();
  await transaction(store.database, ['jobs'], 'readwrite', async tx => request(tx.objectStore('jobs').put(null, 'empty')));
  store.close();
  advance(10_000);
  const reopened = await openBrowserStore(options);
  assert.deepEqual((await reopened.listJobs()).map(job => [job.id, job.status, job.error?.code]), [
    ['busy', 'error', 'INTERRUPTED'],
    ['held', 'held', undefined],
    ['one', 'done', undefined],
  ]);
  await reopened.createJob({ id: 'two', status: 'held' }, new Blob(['second recording']), jobProvenance);
  await reopened.deleteSession('one');
  assert.deepEqual((await reopened.listJobs()).map(job => job.id), ['busy', 'held', 'two']);
  assert.equal(await (await reopened.jobAudio('held')).text(), 'held recording');
  const source = await setup();
  await saved(source.store, 'three');
  assert.deepEqual(await reopened.importArchive(await source.store.exportArchive()), { imported: 1, skipped: 0 });
  assert.deepEqual(await reopened.listSessionIds(), ['three']);
  const target = await setup();
  assert.deepEqual(await target.store.importArchive(await reopened.exportArchive()), { imported: 4, skipped: 0 });
  assert.deepEqual((await target.store.listJobs()).map(job => job.id), ['busy', 'held', 'two']);
  reopened.close(); source.store.close(); target.store.close();
});

test('summaries computed for other headline keys are rebuilt when listed', async () => {
  const { store } = await setup();
  for (const [id, f0] of [['older', 180], ['unversioned', 190]] as const) {
    await store.createJob({ id, status: 'queued' }, new Blob(['recording']), provenance);
    const claim = await store.claimJob(id, 'tab-a');
    assert.ok(claim);
    await store.completeJob(id, claim.generation, 'tab-a', headlinedSession(id, '2026-09-22T00:00:00Z', f0));
  }
  await transaction(store.database, ['session_summaries'], 'readwrite', async tx => {
    const summaries = tx.objectStore('session_summaries');
    const older = await request(summaries.get('older'));
    await request(summaries.put({ ...older, summary: { ...older.summary, headlines: { f0: 1 } }, headlineKeys: ['f0'] }, 'older'));
    const { headlineKeys: _, ...unversioned } = await request(summaries.get('unversioned'));
    await request(summaries.put({ ...unversioned, summary: { ...unversioned.summary, headlines: {} } }, 'unversioned'));
  });
  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary), [
    listedSummary('older', '2026-09-22T00:00:00Z', 180),
    listedSummary('unversioned', '2026-09-22T00:00:00Z', 190),
  ]);
  store.close();
});

test('completion and import write session summaries and deletion removes them', async () => {
  const { store } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording'], { type: 'audio/wav' }), provenance);
  const claim = await store.claimJob('one', 'tab-a');
  assert.ok(claim);
  await store.completeJob('one', claim.generation, 'tab-a', headlinedSession('one', '2026-09-22T00:00:00Z', 190));
  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary), [listedSummary('one', '2026-09-22T00:00:00Z', 190)]);
  const target = await setup();
  await target.store.importArchive(await store.exportArchive());
  assert.deepEqual((await target.store.listSessionSummaries()).map(row => row.summary), [listedSummary('one', '2026-09-22T00:00:00Z', 190)]);
  await store.deleteSession('one');
  assert.deepEqual(await store.listSessionSummaries(), []);
  assert.deepEqual(await store.listSessionIds(), []);
  assert.deepEqual(await target.store.listSessionIds(), ['one']);
  store.close(); target.store.close();
});

test('listing sessions reads summaries, so a corrupt full report still lists', async () => {
  const { store } = await setup();
  await saved(store, 'one');
  await transaction(store.database, ['sessions'], 'readwrite', async tx => {
    const sessions = tx.objectStore('sessions');
    const row = await request(sessions.get('one'));
    row.session.result.timeline = 'corrupt';
    await request(sessions.put(row, 'one'));
  });
  await assert.rejects(store.getSession('one'), { code: 'CONTRACT_INVALID' });
  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary.id), ['one']);
  store.close();
});

test('settings updates serialize across tabs and session deletion removes its speaker vector', async () => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  await Promise.all([
    store.updateSetting<string[]>('speaker-references', rows => [...(rows ?? []), 'one']),
    other.updateSetting<string[]>('speaker-references', rows => [...(rows ?? []), 'two']),
  ]);
  assert.deepEqual((await store.getSetting<string[]>('speaker-references'))?.sort(), ['one', 'two']);
  await saved(store);
  await store.putSetting('speaker-embeddings', [{ session_id: 'one', speaker: { embedding: [0.1] } }, { session_id: 'two', speaker: { embedding: [0.2] } }]);
  await other.deleteSession('one');
  await store.updateSetting<Array<{ session_id: string; speaker: { embedding: number[] } }>>('speaker-embeddings', rows => [...(rows ?? []), { session_id: 'one', speaker: { embedding: [0.3] } }]);
  assert.deepEqual(await store.getSetting('speaker-embeddings'), [{ session_id: 'two', speaker: { embedding: [0.2] } }]);
  store.close(); other.close();
});

test('completed analysis atomically records the models that produced its report', async () => {
  const { store } = await setup();
  await store.createJob({ id: 'modeled', status: 'queued' }, new Blob(['audio']), provenance);
  const claim = await store.claimJob('modeled', 'owner');
  const models = [{ id: 'speaker', version: 'LM', sha256: 'a'.repeat(64) }];
  assert.equal(await store.completeJob('modeled', claim!.generation, 'owner', session('modeled'), models), true);
  models[0].version = 'changed-after-save';
  assert.deepEqual((await store.getSessionRecord('modeled')).provenance.models, [{ id: 'speaker', version: 'LM', sha256: 'a'.repeat(64) }]);
  assert.deepEqual((await store.getJobRecord('modeled')).provenance.models, [{ id: 'speaker', version: 'LM', sha256: 'a'.repeat(64) }]);
  store.close();
});

test('a write that resumes after its staging lease expired removes its own file', async () => {
  const { store, blobs, advance } = await setup();
  const put = blobs.put.bind(blobs);
  let resume!: () => void;
  let writing!: () => void;
  const started = new Promise<void>(resolve => { writing = resolve; });
  blobs.put = async (id, blob) => { writing(); await new Promise<void>(resolve => { resume = resolve; }); await put(id, blob); };
  const created = store.createJob({ id: 'late', status: 'queued' }, new Blob(['late write']), provenance);
  await started;
  advance(3_600_001);
  await store.recover();
  resume();
  await assert.rejects(created, { code: 'WRITE_INTERRUPTED' });
  assert.equal(blobs.files.size, 0);
  assert.equal((await store.all('staging')).length, 0);
  store.close();
});

test('losing IndexedDB while OPFS survives keeps every recording file and lists it as unindexed', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  await saved(store, 'two');
  const files = [...blobs.files.keys()].sort();
  store.close();
  const rebuilt = await openBrowserStore({ indexedDB: new IDBFactory(), blobs, channel: null });
  assert.deepEqual([...blobs.files.keys()].sort(), files);
  assert.deepEqual([...rebuilt.unindexedFiles].sort(), files);
  await saved(rebuilt, 'three');
  await rebuilt.deleteSession('three');
  assert.deepEqual([...blobs.files.keys()].sort(), files);
  rebuilt.close();
});

function deviceFor(store: Awaited<ReturnType<typeof openBrowserStore>>) {
  return createDeviceOperations({ store, packages: {} as PackageInstaller, watchRuntimeDownload: () => () => {}, takes: {} as TakeRecovery,
    release: { runtimeId: 'runtime', runtimeManifestUrl: '/m', runtimeManifestSha256: '0'.repeat(64), noticesUrl: '/n', sourcesUrl: '/s' } });
}

test('settings device operations download and delete only files that still have no database entry', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  const recording = [...blobs.files.keys()];
  store.close();
  const rebuilt = await openBrowserStore({ indexedDB: new IDBFactory(), blobs, channel: null });
  await saved(rebuilt, 'kept');
  const device = deviceFor(rebuilt);
  assert.deepEqual(device.unindexedFiles(), recording);
  assert.equal(await (await device.readUnindexedFile(recording[0])).text(), 'recording');
  const keptAudio = (await rebuilt.getSessionRecord('kept')).audioId!;
  await assert.rejects(device.readUnindexedFile(keptAudio), { code: 'NOT_FOUND' });
  await device.removeUnindexedFiles([...recording, keptAudio]);
  assert.deepEqual(device.unindexedFiles(), []);
  assert.deepEqual([...blobs.files.keys()], [keptAudio]);
  assert.equal(await (await rebuilt.sessionAudio('kept')).text(), 'recording');
  rebuilt.close();
});

test('settings backup import skips recordings already here instead of failing', async () => {
  const source = await setup();
  for (const id of ['one', 'two']) await saved(source.store, id);
  const target = await setup();
  await saved(target.store, 'one');
  const device = deviceFor(target.store);
  assert.deepEqual(await device.importBackup(await source.store.exportArchive()), { imported: 1, skipped: 1 });
  assert.deepEqual((await target.store.listSessionSummaries()).map(row => row.summary.id).sort(), ['one', 'two']);
  const restored = await setup();
  assert.deepEqual(await deviceFor(restored.store).importBackup(await device.exportBackup()), { imported: 2, skipped: 0 });
  source.store.close(); target.store.close(); restored.store.close();
});

test('import never overwrites newer local data or restores data of deleted recordings', async () => {
  const source = await setup();
  for (const id of ['one', 'two', 'three']) await saved(source.store, id);
  await source.store.putSetting('speaker-embeddings', ['one', 'two', 'three'].map((id, index) => ({ session_id: id, speaker: { embedding: [index] } })));
  await source.store.putSetting('app-config', { ...catalogs.config, goal_profile: 'masculine' });
  await source.store.patchPreferences({ display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'full' } }, 0);
  const target = await setup();
  await target.store.importArchive(await source.store.exportArchive(['one', 'two']));
  await target.store.deleteSession('one');
  await target.store.updateSetting<Array<{ session_id: string }>>('speaker-embeddings', rows => [
    ...(rows ?? []).filter(row => row.session_id !== 'two'), { session_id: 'two', speaker: { embedding: [9] } } as { session_id: string },
  ]);
  await target.store.putSetting('app-config', catalogs.config);
  await target.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, (await target.store.getPreferences()).revision);

  assert.deepEqual(await target.store.importArchive(await source.store.exportArchive(), { duplicates: 'skip' }), { imported: 1, skipped: 2 });
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), [
    { session_id: 'two', speaker: { embedding: [9] } },
    { session_id: 'three', speaker: { embedding: [2] } },
  ]);
  assert.deepEqual(await target.store.getSetting('app-config'), catalogs.config);
  assert.deepEqual((await target.store.getPreferences()).value.display, { resonance_unit: 'vtl_cm', default_timeline_zoom: 'full' });
  await assert.rejects(target.store.getSession('one'), { code: 'NOT_FOUND' });
  source.store.close(); target.store.close();
});

test('selective export carries only the selected recordings and their speaker vectors', async () => {
  const source = await setup();
  await saved(source.store, 'one');
  await saved(source.store, 'two');
  await source.store.putSetting('speaker-embeddings', [{ session_id: 'one', speaker: { embedding: [1] } }, { session_id: 'two', speaker: { embedding: [2] } }]);
  await source.store.putSetting('speaker-references', [{ name: 'me', speaker: { embedding: [3] } }]);
  await source.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 0);
  const target = await setup();
  assert.deepEqual(await target.store.importArchive(await source.store.exportArchive(['two'])), { imported: 1, skipped: 0 });
  assert.deepEqual((await target.store.listSessionSummaries()).map(row => row.summary.id), ['two']);
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), [{ session_id: 'two', speaker: { embedding: [2] } }]);
  assert.equal(await target.store.getSetting('speaker-references'), undefined);
  assert.deepEqual((await target.store.getPreferences()).value, { schema_version: 2 });
  source.store.close(); target.store.close();
});

test('a connection replaced by a newer database version asks the user to reload', async () => {
  const { store, options } = await setup();
  const upgrade = options.indexedDB.open('vocal-analyzer', 4);
  await new Promise<void>((resolve, reject) => {
    upgrade.onsuccess = () => { upgrade.result.close(); resolve(); };
    upgrade.onerror = () => reject(upgrade.error);
  });
  await assert.rejects(store.listSessionSummaries(), { code: 'STORAGE_UPGRADED', message: /Reload this page/ });
  store.close();
});

async function withDirectory<T>(getDirectory: () => Promise<unknown>, run: () => Promise<T>): Promise<T> {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { storage: { getDirectory } } });
  try { return await run(); }
  finally { if (original) Object.defineProperty(globalThis, 'navigator', original); }
}
function fakeDirectory(file: object): unknown {
  const directory = { getDirectoryHandle: async () => directory, getFileHandle: async () => file };
  return directory;
}

test('opening file storage reports private-mode and missing write support as storage unavailable', async () => {
  await withDirectory(async () => { throw new DOMException('Security error when calling GetDirectory', 'SecurityError'); }, async () => {
    await assert.rejects(openOpfsBlobs(), { code: 'STORAGE_UNAVAILABLE', message: /normal window/ });
  });
  await withDirectory(async () => fakeDirectory({}), async () => {
    await assert.rejects(openOpfsBlobs(), { code: 'STORAGE_UNAVAILABLE', message: /does not support writing/ });
  });
  const denied = { createWritable: async () => { throw new DOMException('Denied', 'SecurityError'); } };
  await withDirectory(async () => fakeDirectory(denied), async () => {
    await assert.rejects(openOpfsBlobs(), { code: 'STORAGE_UNAVAILABLE' });
  });
  let closed = false;
  const writable = { createWritable: async () => ({ close: async () => { closed = true; } }) };
  await withDirectory(async () => fakeDirectory(writable), async () => { await openOpfsBlobs(); });
  assert.ok(closed);
});

for (const {name, fields} of invalidPracticeDetails) test(`practice import rejects ${name} before writes`, async () => {
  const source = await setup();
  const target = await setup();
  await target.store.createPracticeRecord(validate('PracticeRecord', practiceRecord('kept')));
  const archive = await rewriteArchive(await source.store.exportArchive(), manifest => {
    manifest.settings.push({key: 'practice-record:invalid', value: {...practiceRecord('invalid'), ...fields}});
  }, manifest => JSON.stringify(manifest, (_key, value) =>
    typeof value === 'number' && !Number.isFinite(value) ? 'NONFINITE' : value).replaceAll('"NONFINITE"', '1e999'));
  await assert.rejects(target.store.importArchive(archive), ApplicationError);
  const [kept] = await target.store.listPracticeRecords();
  assert.equal(kept.id, 'kept');
  assert.equal(kept.duration_seconds, 5);
  assert.equal((await target.store.listPracticeRecords()).length, 1);
  source.store.close(); target.store.close();
});

test('offset units and unknown legacy context survive reopening and export/import', async () => {
  const {store, options} = await setup();
  await store.putSetting('practice-record:old', practiceRecord('old'));
  for (const unit of ['hz', 'cents']) await store.createPracticeRecord(validate('PracticeRecord', {
    ...practiceRecord(unit), median_offset: 10, error_unit: unit,
  }));
  store.close();
  const reopened = await openBrowserStore(options);
  const target = await setup();
  await target.store.importArchive(await reopened.exportArchive());
  for (const source of [reopened, target.store]) {
    const rows = await source.listPracticeRecords();
    assert.deepEqual(rows.map(row => [row.id, row.median_offset, row.error_unit]), [
      ['cents', 10, 'cents'], ['hz', 10, 'hz'], ['old', null, null],
    ]);
    const old = rows[2];
    assert.equal(old.context, null);
    assert.equal(old.offset_iqr, null);
    assert.equal(old.scored_seconds, null);
    assert.equal(old.segment_scores, null);
    assert.equal(old.phrase_text, null);
    assert.equal(old.chain_vowel, null);
    assert.equal(old.chain_index, null);
    assert.equal(old.chain_step, null);
  }
  reopened.close(); target.store.close();
});

test('practice writes reject nested nonfinite values without changing stored rows', async () => {
  const {store} = await setup();
  await store.createPracticeRecord(validate('PracticeRecord', practiceRecord('kept')));
  const context = {feedback: {extra: {start_s: NaN}}};
  await assert.rejects(store.createPracticeRecord({...practiceRecord('invalid'), context} as never),
    /finite/);
  assert.deepEqual((await store.listPracticeRecords()).map(row => [row.id, row.duration_seconds]),
    [['kept', 5]]);
  store.close();
});
