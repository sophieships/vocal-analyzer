import assert from 'node:assert/strict';
import takeContext from '../fixtures/web/take_context.json';
import {corruptPracticeDetails, practiceRecord} from './practice-record-fixture';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { createBrowserApplication, type BrowserContext } from '../../web/app/application/browser';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import { openBrowserStore } from '../../web/app/storage/store';
import { request, transaction } from '../../web/app/storage/database';
import type { BlobRepository } from '../../web/app/storage/blobs';
import type { AnalysisReport } from '../../web/app/application/contracts';
import catalog from '../../web/app/application/catalog.json';
import ruleCases from '../fixtures/web/contract_rule_cases.json';
import { BrowserSpeakerInference } from '../../web/app/inference/speaker';
import { speakerAnalysisHooks } from '../../web/app/inference/speaker-analysis';
import { BrowserSpeakerHistory } from '../../web/app/inference/speaker-history';
import { SPEAKER_IDENTITY } from '../../web/app/inference/speaker-identity';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import { recordingFile } from '../../web/app/application/wav';
import { ANALYSIS_MAX_SECONDS, audioDurationSeconds, startAnalysisWithinCap } from '../../web/app/application/audio-length';
import { embedding, FakeWorker, manifest, withWorkerGlobal } from './speaker-fixture';

const agree = async () => true;
const report = validate('AnalysisReport', {
  analysis: {audio_info: {duration_seconds: 1, sample_rate: 16000, num_channels: 1, file_path: 'voice.wav'}, pitch: {mean: 200, median: 200, min: 180, max: 220, std_dev: 10, range: 40, percentage_voiced: 1}, formants: {}, harmonicity: {mean_hnr_db: null}, spectral_tilt: null},
  timeline: {duration: 1, pitch_contour: [[0, null]], formant_tracks: [], intensity_contour: [], waveform_samples: [], waveform_sample_rate: 4000}, metrics: [],
});
async function setup(locks: LockManager | null = memoryLocks()) {
  const files = new Map<string, Blob>();
  const blobs: BlobRepository = {
    async put(id, blob) {files.set(id, blob);},
    async get(id) {return files.get(id) ?? Promise.reject(new DOMException('Missing', 'NotFoundError'));},
    async remove(id) {files.delete(id);},
    async keys() {return [...files.keys()];},
  };
  let now = 1000;
  const options = {indexedDB: new IDBFactory(), blobs, channel: null, locks, now: () => now};
  const store = await openBrowserStore(options);
  const context: BrowserContext = {store, identity: {id: 'test-runtime', version: '1'}, runtime: {
    async analyze(task) { assert.equal(await task.file.text(), 'source'); return report; },
    async presentReport(value) {return value;}, cancel() {}, dispose() {},
    async synthesize() {assert.fail('No sketch was requested.');},
  }, exercises: async () => validate('ExerciseLibrary', catalog.exercises.feminine_reference)};
  return {context, options, files, advance: (delta: number) => { now += delta; }};
}
function terminal(app: ReturnType<typeof createBrowserApplication>, id: string): Promise<string> {
  return new Promise(resolve => {
    const subscription = app.watchJob(id, event => {
      if (event.type === 'done' || event.type === 'error') {subscription.close(); resolve(event.type);}
    });
  });
}

test('upload saves original audio and report, reload plays, rerun compares, export and delete persist', async () => {
  const {context, options} = await setup();
  const app = createBrowserApplication(context);
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  assert.equal((await app.listSessions()).items.length, 1);
  app.dispose(); context.store.close();
  const store = await openBrowserStore(options);
  const reopened = createBrowserApplication({...context, store});
  const original = await reopened.getSession(accepted.job_id);
  assert.deepEqual(original.result, report);
  const audio = await reopened.sessionAudio(accepted.job_id);
  assert.equal(await (await fetch(audio.url)).text(), 'source');
  audio.release(); audio.release();
  await assert.rejects(fetch(audio.url));
  const rerun = await reopened.rerunSession(accepted.job_id, {adaptive_pitch: false});
  assert.notEqual(rerun.job_id, accepted.job_id);
  assert.equal(await terminal(reopened, rerun.job_id), 'done');
  assert.equal((await reopened.listSessions()).items.length, 2);
  await reopened.deleteSession(accepted.job_id);
  assert.equal((await reopened.listSessions()).items.length, 1);
  await assert.rejects(reopened.getSession(accepted.job_id), {code: 'NOT_FOUND'});
  reopened.dispose(); store.close();
});

test('failed and cancelled analyses retain source audio and retry the same recording identity', async () => {
  const {context} = await setup();
  let fail = true;
  context.runtime.analyze = async () => {if (fail) throw new ApplicationError('PACKAGE_FAILURE', 'Runtime unavailable'); return report;};
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'error');
  assert.equal((await app.getJob(id)).error?.code, 'PACKAGE_FAILURE');
  assert.equal(await (await context.store.jobAudio(id)).text(), 'source');
  fail = false;
  await app.submitHeldJob(id);
  assert.equal(await terminal(app, id), 'done');
  context.runtime.analyze = (_task, _progress, signal) => new Promise((_resolve, reject) => signal!.addEventListener('abort', () => reject(new ApplicationError('CANCELLED', 'Cancelled')), {once: true}));
  const next = await app.startAnalysis(new File(['source'], 'cancel.wav'), {});
  await app.cancelJob(next.job_id);
  assert.equal((await app.getJob(next.job_id)).error?.code, 'CANCELLED');
  assert.equal(await (await context.store.jobAudio(next.job_id)).text(), 'source');
  app.dispose(); context.store.close();
});

test('submitting a recording that was already submitted is refused with its status, as the server refuses it', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  const {job_id: done} = await app.finalizeRecording(new File(['source'], 'done.wav'), {}, 'hold');
  await app.submitHeldJob(done);
  assert.equal(await terminal(app, done), 'done');
  await assert.rejects(app.submitHeldJob(done), {code: 'JOB_STATE', status: 409, details: {status: 'done'}});
  const {job_id: queued} = await app.finalizeRecording(new File(['source'], 'queued.wav'), {}, 'hold');
  // Another tab queued it and has not started it yet.
  await context.store.submitHeldJob(queued);
  await assert.rejects(app.submitHeldJob(queued), {code: 'JOB_STATE', status: 409, details: {status: 'queued'}});
  await assert.rejects(context.store.submitHeldJob(queued), {code: 'JOB_STATE', status: 409, details: {status: 'queued'}});
  await assert.rejects(app.submitHeldJob('missing'), {code: 'NOT_FOUND', status: 404});
  app.dispose(); context.store.close();
});

test('saving a recording asks for persistent storage, and a refused request keeps the recording', async () => {
  const {context} = await setup();
  let savedWhenRequested!: (ids: string[]) => void;
  const requested = new Promise<string[]>(resolve => { savedWhenRequested = resolve; });
  context.requestPersistence = async () => {
    savedWhenRequested((await context.store.listJobs()).map(job => job.id));
    throw new DOMException('Not allowed', 'NotAllowedError');
  };
  const app = createBrowserApplication(context);
  const held = await app.finalizeRecording(new File(['source'], 'take.wav'), {}, 'hold');
  assert.deepEqual(await requested, [held.job_id]);
  assert.equal((await app.getJob(held.job_id)).status, 'held');
  assert.equal(await (await context.store.jobAudio(held.job_id)).text(), 'source');
  app.dispose(); context.store.close();
});

test('a recording longer than the analysis cap is reported and refused before it is stored, or its beginning analyzed when the person agrees', async () => {
  const {context} = await setup();
  const analyzed: number[] = [];
  context.runtime.analyze = async task => { analyzed.push((await audioDurationSeconds(task.file))!); return report; };
  const app = createBrowserApplication(context);
  const rate = 8000;
  const long = recordingFile([new Int16Array((ANALYSIS_MAX_SECONDS + 30) * rate).buffer], (ANALYSIS_MAX_SECONDS + 30) * rate, rate, 'long.wav');
  assert.equal((await app.getCapabilities()).analysisMaxSeconds, ANALYSIS_MAX_SECONDS);

  await assert.rejects(app.startAnalysis(long, {}), (error: ApplicationError) =>
    error.code === 'AUDIO_TOO_LONG' && /2 min 30 s long.*up to 2 minutes/.test(error.message));
  await assert.rejects(app.finalizeRecording(long, {}, 'hold'), {code: 'AUDIO_TOO_LONG'});
  const questions: string[] = [];
  assert.equal(await startAnalysisWithinCap(app, long, {}, message => { questions.push(message); return false; }), null);
  assert.deepEqual(await context.store.listJobs(), []);
  assert.match(questions[0], /Analyze the first 2 minutes\?/);

  const accepted = await startAnalysisWithinCap(app, long, {}, () => true);
  assert.equal(await terminal(app, accepted!.job_id), 'done');
  assert.deepEqual(analyzed, [ANALYSIS_MAX_SECONDS]);
  assert.equal(await audioDurationSeconds(await context.store.sessionAudio(accepted!.job_id)), ANALYSIS_MAX_SECONDS);

  // A take that reaches the cap exactly is kept whole.
  const take = recordingFile([new Int16Array(ANALYSIS_MAX_SECONDS * rate).buffer], ANALYSIS_MAX_SECONDS * rate, rate, 'take.wav');
  const held = await app.finalizeRecording(take, {}, 'hold');
  assert.equal((await app.getJob(held.job_id)).status, 'held');
  app.dispose(); context.store.close();
});

// Stands in for WebAudio's decoder: 'stereo' decodes to three stereo samples at the context's
// rate, 'long' to 2 min 30 s of silence at 8 kHz, and anything else is unreadable.
class FakeOfflineAudioContext {
  constructor(readonly channels: number, readonly length: number, readonly sampleRate: number) {}
  async decodeAudioData(bytes: ArrayBuffer) {
    const text = new TextDecoder().decode(bytes);
    const channels = text === 'stereo' ? [Float32Array.of(0.5, -0.25, 1), Float32Array.of(0.25, 0.25, 0)]
      : text === 'long' ? [new Float32Array((ANALYSIS_MAX_SECONDS + 30) * 8000)] : null;
    if (!channels) throw new DOMException('Unable to decode audio data', 'EncodingError');
    return {length: channels[0].length, numberOfChannels: channels.length, sampleRate: text === 'long' ? 8000 : this.sampleRate,
      getChannelData: (channel: number) => channels[channel]};
  }
}

test('an M4A or FLAC upload is decoded to a mono WAV before it is stored and analyzed', async () => {
  const {context} = await setup();
  const analyzed: string[] = [];
  context.runtime.analyze = async task => { analyzed.push(task.file.name); return report; };
  Object.defineProperty(globalThis, 'OfflineAudioContext', {configurable: true, value: FakeOfflineAudioContext});
  try {
    const app = createBrowserApplication(context);
    const accepted = await app.startAnalysis(new File(['stereo'], 'Memo 1.M4A', {type: 'audio/mp4'}), {});
    assert.equal(await terminal(app, accepted.job_id), 'done');
    assert.deepEqual(analyzed, ['Memo 1.wav']);
    assert.equal((await app.listSessions()).items[0].filename, 'Memo 1.wav');
    const stored = await context.store.sessionAudio(accepted.job_id);
    const header = new DataView(await stored.slice(0, 44).arrayBuffer());
    assert.equal(new TextDecoder().decode(await stored.slice(0, 4).arrayBuffer()), 'RIFF');
    assert.equal(header.getUint16(22, true), 1);
    assert.equal(header.getUint32(24, true), 48000);
    // The two channels averaged, then scaled by 32767 and rounded half to even.
    assert.deepEqual([...new Int16Array(await stored.slice(44).arrayBuffer())], [12288, 0, 16384]);

    await assert.rejects(app.startAnalysis(new File(['not audio'], 'memo.flac'), {}), (error: ApplicationError) =>
      error.code === 'INVALID_AUDIO' && /could not read the \.flac file/.test(error.message));
    assert.equal((await context.store.listJobs()).length, 1);

    const cut = await startAnalysisWithinCap(app, new File(['long'], 'long.flac'), {}, () => true);
    assert.equal(await terminal(app, cut!.job_id), 'done');
    assert.equal(await audioDurationSeconds(await context.store.sessionAudio(cut!.job_id)), ANALYSIS_MAX_SECONDS);
    app.dispose(); context.store.close();
  } finally {
    Reflect.deleteProperty(globalThis, 'OfflineAudioContext');
  }
});

test('browser preferences enforce catalog rules and revision conflicts; practice save is idempotent', async () => {
  const {context} = await setup();
  const first = createBrowserApplication(context), second = createBrowserApplication(context);
  await first.getPreferences(); await second.getPreferences();
  await first.patchPreferences({display: {resonance_unit: 'vtl_cm'}});
  await assert.rejects(second.patchPreferences({display: {resonance_unit: 'dispersion_hz'}}), {code: 'PREFERENCES_CONFLICT'});
  await assert.rejects(first.patchPreferences({layout: {studio: [{id: 'x', type: 'unknown'}]}}));
  const record = {duration_seconds: 3, record_id: 'stable'};
  assert.equal((await first.createPracticeRecord(record)).id, 'stable');
  await first.createPracticeRecord(record);
  assert.equal((await first.listPracticeRecords()).items.length, 1);
  await first.deletePracticeRecord('stable');
  assert.equal((await first.listPracticeRecords()).items.length, 0);
  first.dispose(); second.dispose(); context.store.close();
});

test('browser practice save stamps the live resonance estimator when a dispersion median is present', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  const voiced = await app.createPracticeRecord({duration_seconds: 12, median_dispersion_hz: 1105.5});
  assert.equal(voiced.dispersion_estimator, 'live_lpc_f1_f3_v1');
  const silent = await app.createPracticeRecord({duration_seconds: 4, median_pitch_hz: 180});
  assert.equal(silent.dispersion_estimator, null);
  app.dispose(); context.store.close();
});

test('an analysis whose lease lapsed without a takeover saves its result', async () => {
  const {context, advance} = await setup();
  context.runtime.analyze = async () => { advance(10 * 60_000); return report; };
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'done');
  assert.equal((await app.getJob(id)).status, 'done');
  assert.equal((await app.listSessions()).items.length, 1);
  app.dispose(); context.store.close();
});

test('without Web Locks, an analysis taken over by another tab reports the stored outcome instead of an expired claim', async () => {
  const {context, options, advance} = await setup(null);
  const other = await openBrowserStore(options);
  let finish!: () => void;
  const started = new Promise<void>(resolve => {
    context.runtime.analyze = () => { resolve(); return new Promise(done => { finish = () => done(report); }); };
  });
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  const outcome = terminal(app, id);
  await started;
  advance(10 * 60_000);
  const takeover = await other.claimJob(id, 'other-tab');
  assert.ok(takeover);
  const session = {id, filename: 'voice.wav', label: null, timestamp: '2026-09-22T00:00:00Z', has_audio: true, result: report};
  assert.equal(await other.completeJob(id, takeover.generation, 'other-tab', session), true);
  finish();
  assert.equal(await outcome, 'done');
  assert.equal((await app.listSessions()).items.length, 1);
  app.dispose(); other.close(); context.store.close();
});

test('an unreadable recording ends its job in an error state', async () => {
  const {context, files} = await setup();
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.finalizeRecording(new File(['source'], 'lost.wav'), {}, 'hold');
  files.delete((await context.store.getJobRecord(id)).audioId);
  await app.submitHeldJob(id);
  assert.equal(await terminal(app, id), 'error');
  const job = await app.getJob(id);
  assert.equal(job.status, 'error');
  assert.equal(job.error?.code, 'RECORDING_UNREADABLE');
  assert.equal(await context.store.claimJob(id, 'other-tab'), null);
  app.dispose(); context.store.close();
});

test('a result whose session identity is already taken ends the job in an error state', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  context.runtime.analyze = async task => {
    const {store} = context;
    const record = {session: {id: task.jobId, filename: 'other.wav', label: null, timestamp: '2026-09-22T00:00:00Z', has_audio: true, result: report}, audioId: null, audioType: null, provenance: (await store.getJobRecord(task.jobId)).provenance};
    await transaction(store.database, ['sessions'], 'readwrite', async tx => { await request(tx.objectStore('sessions').add(record, task.jobId)); });
    return report;
  };
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'error');
  assert.equal((await app.getJob(id)).error?.code, 'SESSION_EXISTS');
  assert.equal(await (await context.store.jobAudio(id)).text(), 'source');
  app.dispose(); context.store.close();
});

test('the saved session records the models the analysis used', async () => {
  const {context} = await setup();
  const models = [{id: 'speaker-model', version: 'LM', sha256: 'a'.repeat(64)}];
  context.beforeAnalysis = async task => ({...task, modelProvenance: models});
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'done');
  assert.deepEqual((await context.store.getSessionRecord(id)).provenance.models, models);
  app.dispose(); context.store.close();
});

test('a failure saving session data fails the job, keeps the recording and succeeds on retry', async () => {
  const {context} = await setup();
  const saved: string[] = [];
  let fail = true;
  context.beforeSessionSaved = async session => {
    if (fail) throw new ApplicationError('STORAGE_FAILURE', 'Speaker history could not be saved.');
    saved.push(session.id);
  };
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'error');
  const {error} = await app.getJob(id);
  assert.equal(error?.code, 'STORAGE_FAILURE');
  assert.equal(error?.message, 'Speaker history could not be saved.');
  assert.equal((await app.listSessions()).items.length, 0);
  assert.equal(await (await context.store.jobAudio(id)).text(), 'source');
  fail = false;
  await app.submitHeldJob(id);
  assert.equal(await terminal(app, id), 'done');
  assert.deepEqual(saved, [id]);
  assert.equal((await app.listSessions()).items.length, 1);
  app.dispose(); context.store.close();
});

/** Speaker hooks over the real scheduler's live reservations; `hold` keeps each speaker model inference running until released. */
function withSpeaker(context: BrowserContext, hold = false) {
  const acoustic = new BrowserAnalysisRuntime({manifestUrl: 'https://test.invalid/runtime/manifest.json',
    createWorker: () => new FakeWorker(worker => setImmediate(() => worker.reply({kind: 'speaker-features', frames: 1, features: new Float32Array(80)})))});
  const held: Array<() => void> = [];
  let reservations = 0;
  const speaker = new BrowserSpeakerInference({
    manifestUrl: 'https://test.invalid/runtime/manifest.json',
    runtime: {reserveLive: signal => { reservations += 1; return acoustic.reserveLive(signal); }},
    packages: {
      async status() { return {manifest}; },
      async acquire() { return {manifest: manifest as any, readAsset: async () => new Uint8Array([1]), release() {}}; },
      async remove() {},
    },
    createWorker: () => new FakeWorker(worker => {
      const reply = () => worker.reply({type: 'complete', embedding});
      if (hold) held.push(reply); else setImmediate(reply);
    }),
  });
  const analyzed: string[] = [];
  context.runtime.analyze = async task => {
    if (task.speakerEmbedding) analyzed.push(task.jobId);
    return report;
  };
  Object.assign(context, speakerAnalysisHooks(speaker, new BrowserSpeakerHistory(context.store, speaker)));
  return {analyzed, held, reservations: () => reservations, dispose: () => acoustic.dispose()};
}
async function until(condition: () => boolean) {
  for (let turn = 0; turn < 1000 && !condition(); turn++) await new Promise(resolve => setImmediate(resolve));
  assert.ok(condition());
}

test('analyses queued together each get a speaker embedding', () => withWorkerGlobal(async () => {
  const {context} = await setup();
  const speaker = withSpeaker(context, true);
  const app = createBrowserApplication(context);
  try {
    const ids = await Promise.all(['one.wav', 'two.wav'].map(async name => (await app.startAnalysis(new File(['source'], name), {})).job_id));
    const outcomes = Promise.all(ids.map(id => terminal(app, id)));
    // The second analysis asks for the worker while the first speaker inference still holds it.
    await until(() => speaker.held.length === 1 && speaker.reservations() === 2);
    speaker.held[0]();
    await until(() => speaker.held.length === 2);
    speaker.held[1]();
    assert.deepEqual(await outcomes, ['done', 'done']);
    assert.deepEqual(speaker.analyzed.sort(), [...ids].sort());
    for (const id of ids) {
      assert.deepEqual((await context.store.getSessionRecord(id)).provenance.models.map(model => model.id), [SPEAKER_IDENTITY.model_name, 'wespeaker-preprocessing']);
    }
    const saved = await context.store.getSetting<Array<{session_id: string}>>('speaker-embeddings');
    assert.deepEqual(saved?.map(row => row.session_id).sort(), [...ids].sort());
  } finally { app.dispose(); speaker.dispose(); context.store.close(); }
}));

test('cancelling an analysis waiting for the speaker model ends it as cancelled', () => withWorkerGlobal(async () => {
  const {context} = await setup();
  const speaker = withSpeaker(context, true);
  const app = createBrowserApplication(context);
  try {
    const first = (await app.startAnalysis(new File(['source'], 'one.wav'), {})).job_id;
    await until(() => speaker.held.length === 1);
    const second = (await app.startAnalysis(new File(['source'], 'two.wav'), {})).job_id;
    await until(() => speaker.reservations() === 2);
    const cancelled = terminal(app, second);
    await app.cancelJob(second);
    assert.equal(await cancelled, 'error');
    assert.equal((await app.getJob(second)).error?.code, 'CANCELLED');
    const done = terminal(app, first);
    speaker.held[0]();
    assert.equal(await done, 'done');
    assert.deepEqual(speaker.analyzed, [first]);
    assert.equal(speaker.held.length, 1);
  } finally { app.dispose(); speaker.dispose(); context.store.close(); }
}));

async function logged(errors: {mock: {callCount(): number}}, count: number) {
  for (let turn = 0; turn < 100 && errors.mock.callCount() < count; turn++) await new Promise(resolve => setTimeout(resolve, 1));
}

test('startup failures are logged and later operations report the storage error', async t => {
  const errors = t.mock.method(console, 'error', () => {});
  const unavailable = new ApplicationError('STORAGE_UNAVAILABLE', 'This browser needs IndexedDB support.');
  const failed = createBrowserApplication(Promise.reject(unavailable));
  await logged(errors, 1);
  assert.equal(errors.mock.calls[0]?.arguments[1], unavailable);
  await assert.rejects(failed.getJob('any'), {code: 'STORAGE_UNAVAILABLE'});
  failed.dispose();

  const {context} = await setup();
  const broken = new ApplicationError('CONTRACT_INVALID', 'A saved job is unreadable.');
  context.store.listJobs = async () => { throw broken; };
  const app = createBrowserApplication(context);
  await logged(errors, 2);
  assert.equal(errors.mock.calls[1]?.arguments[1], broken);
  app.dispose(); context.store.close();
});

test('reading targets or exercises does not make a stale preference edit current', async () => {
  const {context, options} = await setup();
  const tab = createBrowserApplication(context);
  const store = await openBrowserStore(options);
  const other = createBrowserApplication({...context, store});
  await tab.getPreferences();
  await other.patchPreferences({display: {resonance_unit: 'vtl_cm'}});
  await tab.getTargets();
  await tab.getExercises(agree);
  await assert.rejects(tab.patchPreferences({display: {resonance_unit: 'dispersion_hz'}}), {code: 'PREFERENCES_CONFLICT'});
  assert.equal((await tab.getPreferences()).display?.resonance_unit, 'vtl_cm');
  assert.equal((await tab.patchPreferences({display: {resonance_unit: 'dispersion_hz'}})).display?.resonance_unit, 'dispersion_hz');
  tab.dispose(); other.dispose(); context.store.close(); store.close();
});

test('browser preference and practice-record rules accept and reject the same inputs as the Python API', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  const verdict = (attempt: Promise<unknown>) => attempt.then(() => true, (error: unknown) => {
    assert.ok(error instanceof ApplicationError, String(error));
    return false;
  });
  for (const {name, patch, valid} of ruleCases.preferences_patch) {
    assert.equal(await verdict(app.patchPreferences(patch as never)), valid, name);
  }
  for (const {name, record, valid} of ruleCases.practice_record_create) {
    assert.equal(await verdict(app.createPracticeRecord(record as never)), valid, name);
  }
  app.dispose(); context.store.close();
});

test('session list headlines carry only the shared headline keys and leave out null values', async () => {
  const {context} = await setup();
  const metric = (key: string, value: number | null) => ({key, label: key, category: 'primary' as const, value});
  const scored = {...report, metrics: [metric('f0', 210), metric('formant_dispersion', null), metric('hnr', 12)]};
  const app = createBrowserApplication({...context, runtime: {...context.runtime, async analyze() { return scored; }}});
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  const sessions = validate('SessionList', await app.listSessions());
  assert.deepEqual(sessions.items[0].headlines, {f0: 210});
  app.dispose(); context.store.close();
});

test('session list carries the method versions Python resolved for each headline', async () => {
  const {context} = await setup();
  const versions = {f0: '1', formant_dispersion: '2', pitch_expressiveness: '1'};
  const app = createBrowserApplication({...context, runtime: {...context.runtime, async analyze() { return {...report, method_versions: versions}; }}});
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  const sessions = validate('SessionList', await app.listSessions());
  assert.deepEqual(sessions.items[0].method_versions, versions);
  app.dispose(); context.store.close();
});

test('targets resolve without the analysis runtime; exercises ask for it only once recordings exist', async () => {
  const {context} = await setup();
  const personal = validate('ExerciseLibrary', {...catalog.exercises.feminine_reference, items: catalog.exercises.feminine_reference.items.slice(0, 1)});
  const runtimeReports: unknown[] = [];
  const app = createBrowserApplication({...context, exercises: async reports => { runtimeReports.push(reports); return personal; }});
  await app.patchPreferences({target_overrides: {pitch: {low: 170, high: 240}}});
  const profile = catalog.profiles.profiles.find(item => item.key === catalog.config.goal_profile)!;
  const {resonance, expressiveness} = profile.target_bands;
  const expected = {targets: {pitch: {low: 170, high: 240}, resonance, expressiveness}, target_directions: profile.target_directions};
  assert.deepEqual(await app.getTargets(), expected);
  assert.deepEqual(validate('SessionList', await app.listSessions()).targets, expected.targets);
  const questions: string[] = [];
  const answer = (yes: boolean) => async () => { questions.push('asked'); return yes; };
  assert.deepEqual(await app.getExercises(answer(false)), catalog.exercises.feminine_reference);
  assert.deepEqual(questions, []);
  assert.deepEqual(runtimeReports, []);
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  await assert.rejects(app.getExercises(answer(false)), {code: 'CANCELLED'});
  assert.deepEqual(runtimeReports, []);
  assert.deepEqual(await app.getExercises(answer(true)), personal);
  assert.deepEqual(questions, ['asked', 'asked']);
  assert.deepEqual(runtimeReports, [[{analysis: report.analysis}]]);
  app.dispose(); context.store.close();
});

test('the exercise library follows the goal profile with and without saved recordings', async () => {
  const {context} = await setup();
  const goals: string[] = [];
  const app = createBrowserApplication({...context, exercises: async (_reports, {config}) => {
    goals.push(config.goal_profile);
    return catalog.exercises.feminine_reference;
  }});
  await app.getExercises(agree);
  await app.updateConfig({goal_profile: 'masculine_reference'});
  assert.deepEqual(await app.getExercises(agree), catalog.exercises.masculine_reference);
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  await app.getExercises(agree);
  await app.updateConfig({goal_profile: 'androgynous_reference'});
  await app.getExercises(agree);
  assert.deepEqual(goals, ['masculine_reference', 'androgynous_reference']);
  app.dispose(); context.store.close();
});

test('exercises are built once per saved-session list from the analysis sections only', async () => {
  const {context} = await setup();
  const personal = validate('ExerciseLibrary', {...catalog.exercises.feminine_reference, items: catalog.exercises.feminine_reference.items.slice(0, 1)});
  const requests: AnalysisReport[][] = [];
  let release = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  const app = createBrowserApplication({...context, exercises: async reports => { requests.push(reports); await held; return personal; }});
  const first = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, first.job_id), 'done');
  const concurrent = Promise.all([app.getExercises(agree), app.getExercises(agree)]);
  release();
  assert.deepEqual(await concurrent, [personal, personal]);
  assert.deepEqual(await app.getExercises(agree), personal);
  assert.deepEqual(requests, [[{analysis: report.analysis}]]);
  const second = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, second.job_id), 'done');
  await app.getExercises(agree);
  await app.deleteSession(first.job_id);
  await app.getExercises(agree);
  assert.deepEqual(requests.map(reports => reports.length), [1, 2, 1]);
  app.dispose();
  await assert.rejects(app.getExercises(agree), {code: 'APPLICATION_CLOSED'});
  context.store.close();
});

test('the goal profile counts as chosen only once an update names it', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  assert.equal((await app.getConfig()).goal_profile_chosen, false);
  await app.updateConfig({show_classification: false});
  assert.equal((await app.getConfig()).goal_profile_chosen, false);
  await app.updateConfig({goal_profile: 'custom_tracking_only'});
  const config = await app.getConfig();
  assert.equal(config.goal_profile_chosen, true);
  assert.equal(config.goal_profile, 'custom_tracking_only');
  const {goal_profile_chosen: _, ...legacy} = catalog.config;
  await context.store.putSetting('app-config', legacy);
  assert.equal((await app.getConfig()).goal_profile_chosen, true, 'a config saved before the flag existed holds a choice');
  app.dispose(); context.store.close();
});

test('saved analysis defaults persist beside later config changes, and an invalid pair is refused', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  await app.updateConfig({pitch_floor: 90, pitch_ceiling: 450, formant_mode: 'whole', sibilant_method: 'off'});
  await app.updateConfig({goal_profile: catalog.config.goal_profile});
  const settings = (await app.getConfig()).analysis_settings;
  assert.deepEqual([settings.pitch_floor, settings.pitch_ceiling, settings.formant_mode, settings.sibilant_method],
    [90, 450, 'whole', 'off']);
  await assert.rejects(app.updateConfig({pitch_floor: 500}), {code: 'CONTRACT_INVALID'});
  assert.equal((await app.getConfig()).analysis_settings.pitch_floor, 90, 'a rejected update leaves the saved value');
  app.dispose(); context.store.close();
});

test('a browser sketch of a take renders from its saved report, a target sketch from the goal alone', async () => {
  const {context} = await setup();
  const requests: {kind: string; report: unknown; goal: string}[] = [];
  context.runtime.synthesize = async (sketch, saved, {config}) => {
    requests.push({kind: sketch.kind, report: saved, goal: config.goal_profile});
    return {wav_base64: btoa('RIFF sketch'), params: {f0_hz: 200, formants_hz: [700, 1220, 2600, 3500, 4500], bandwidths_hz: [86, 89, 164, 200, 250],
      oq: 0.6, tilt_db: 0, ah_db: 0, duration_s: 1.5, provenance: [], vowel: null, measured_slope_db_per_oct: null}};
  };
  const app = createBrowserApplication(context);
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  const take = await app.synthesizeSketch({kind: 'take', session_id: accepted.job_id});
  assert.equal(take.params.f0_hz, 200);
  assert.equal(await (await fetch(take.audio.url)).text(), 'RIFF sketch');
  take.audio.release();
  const target = await app.synthesizeSketch({kind: 'target', vowel: 'a'});
  target.audio.release();
  assert.equal(requests.length, 2);
  assert.equal(requests[0].kind, 'take');
  assert.equal((requests[0].report as AnalysisReport).analysis.pitch.median, 200);
  assert.deepEqual([requests[1].kind, requests[1].report, requests[1].goal], ['target', undefined, 'feminine_reference']);
  await assert.rejects(app.synthesizeSketch({kind: 'take', session_id: 'missing'}), {code: 'NOT_FOUND'});
  await assert.rejects(app.synthesizeSketch({kind: 'take'} as never), {code: 'CONTRACT_INVALID'});
  assert.equal(requests.length, 2);
  app.dispose(); context.store.close();
});


for (const started_at of ['yesterday', '2026-10-19T10:00:00']) test(`practice create rejects timestamp ${started_at} before storing`, async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  await assert.rejects(app.createPracticeRecord({duration_seconds: 5, record_id: 'invalid',
    context: {...takeContext, started_at}} as never), {code: 'CONTRACT_INVALID'});
  assert.deepEqual((await app.listPracticeRecords()).items, []);
  assert.equal(await context.store.getSetting('practice-record:invalid'), undefined);
  app.dispose(); context.store.close();
});

for (const {name, field, value} of corruptPracticeDetails) test(`practice listing nulls ${name} while writes reject it`, async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  await app.createPracticeRecord({duration_seconds: 7, record_id: 'kept'});
  await assert.rejects(app.createPracticeRecord({duration_seconds: 5, record_id: 'corrupt',
    [field]: value} as never), {code: 'CONTRACT_INVALID'});
  await assert.rejects(context.store.createPracticeRecord({...practiceRecord('corrupt'),
    [field]: value} as never), {code: 'CONTRACT_INVALID'});
  await context.store.putSetting('practice-record:corrupt', {...practiceRecord('corrupt'), [field]: value});
  const {items} = await app.listPracticeRecords();
  assert.deepEqual(items.map(row => row.id).sort(), ['corrupt', 'kept']);
  assert.equal(items.find(row => row.id === 'corrupt')![field], null);
  assert.equal(items.find(row => row.id === 'corrupt')!.duration_seconds, 5);
  assert.equal(items.find(row => row.id === 'kept')!.duration_seconds, 7);
  app.dispose(); context.store.close();
});
