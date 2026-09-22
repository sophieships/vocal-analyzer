import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { createBrowserApplication, type BrowserContext } from '../../web/app/application/browser';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import { openBrowserStore } from '../../web/app/storage/store';
import type { BlobRepository } from '../../web/app/storage/blobs';
import catalog from '../../web/app/application/catalog.json';
import ruleCases from '../fixtures/web/contract_rule_cases.json';

const report = validate('AnalysisReport', {
  analysis: {audio_info: {duration_seconds: 1, sample_rate: 16000, num_channels: 1, file_path: 'voice.wav'}, pitch: {mean: 200, median: 200, min: 180, max: 220, std_dev: 10, range: 40, percentage_voiced: 1}, formants: {}, harmonicity: {mean_hnr_db: null}, spectral_tilt: null},
  timeline: {duration: 1, pitch_contour: [[0, null]], formant_tracks: [], intensity_contour: [], waveform_samples: [], waveform_sample_rate: 4000}, metrics: [],
});
async function setup() {
  const files = new Map<string, Blob>();
  const blobs: BlobRepository = {
    async put(id, blob) {files.set(id, blob);},
    async get(id) {return files.get(id)!;},
    async remove(id) {files.delete(id);},
    async keys() {return [...files.keys()];},
  };
  const options = {indexedDB: new IDBFactory(), blobs, channel: null};
  const store = await openBrowserStore(options);
  const context: BrowserContext = {store, identity: {id: 'test-runtime', version: '1'}, runtime: {
    async analyze(task) { assert.equal(await task.file.text(), 'source'); return report; },
    async presentReport(value) {return value;}, cancel() {}, dispose() {},
  }, metadata: async () => ({targets: {targets: {}, target_directions: {}}, exercises: validate('ExerciseLibrary', catalog.exercises)})};
  return {context, options, files};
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
  assert.equal(JSON.parse(await (await reopened.exportSession(accepted.job_id)).text()).id, accepted.job_id);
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

test('reading targets or exercises does not make a stale preference edit current', async () => {
  const {context, options} = await setup();
  const tab = createBrowserApplication(context);
  const store = await openBrowserStore(options);
  const other = createBrowserApplication({...context, store});
  await tab.getPreferences();
  await other.patchPreferences({display: {resonance_unit: 'vtl_cm'}});
  await tab.getTargets();
  await tab.getExercises();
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
