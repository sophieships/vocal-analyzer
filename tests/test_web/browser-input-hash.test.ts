import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { report, setup } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import { ANALYSIS_MAX_SECONDS, startAnalysisWithinCap } from '../../web/app/application/audio-length';
import { recordingFile } from '../../web/app/application/wav';
import { request, transaction } from '../../web/app/storage/database';
import type { StoredJob } from '../../web/app/storage/types';

const hash = async (blob: Blob) => createHash('sha256').update(new Uint8Array(await blob.arrayBuffer())).digest('hex');
// sha256 of the six bytes "source", which the fixture runtime expects every analysed file to hold.
const SOURCE_SHA256 = '41cf6794ba4200b839c53531555f0f3998df4cbb01a4d5cb0b94e3ca5e23947d';

function terminal(app: ReturnType<typeof createBrowserApplication>, id: string): Promise<string> {
  return new Promise(resolve => {
    const subscription = app.watchJob(id, event => {
      if (event.type === 'done' || event.type === 'error') { subscription.close(); resolve(event.type); }
    });
  });
}

test('an upload records the sha256 of its bytes, and a rerun keeps it and names the session it reruns', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, id), 'done');
  const saved = (await context.store.getSessionRecord(id)).provenance;
  assert.deepEqual([saved.input_sha256, saved.stored_sha256, saved.rerun_of], [SOURCE_SHA256, null, null]);

  const {job_id: rerun} = await app.rerunSession(id, {adaptive_pitch: false});
  assert.equal(await terminal(app, rerun), 'done');
  const again = (await context.store.getSessionRecord(rerun)).provenance;
  assert.deepEqual([again.input_sha256, again.stored_sha256, again.rerun_of], [SOURCE_SHA256, null, id]);
  app.dispose(); context.store.close();
});

test('a held take records its hash when it is saved, before it is analysed', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.finalizeRecording(new File(['source'], 'take.wav'), {}, 'hold');
  const row = await transaction(context.store.database, ['jobs'], 'readonly', async tx => request<StoredJob>(tx.objectStore('jobs').get(id)));
  assert.equal(row.provenance.input_sha256, SOURCE_SHA256);
  assert.equal(row.provenance.stored_sha256, null);
  app.dispose(); context.store.close();
});

test('an over-length upload cut to the cap records the original file as its input and the cut file as stored, through a rerun too', async () => {
  const {context} = await setup();
  context.runtime.analyze = async () => report;
  const app = createBrowserApplication(context);
  const rate = 8000;
  const frames = (ANALYSIS_MAX_SECONDS + 30) * rate;
  const samples = Int16Array.from({length: frames}, (_, i) => i % 7);
  const long = recordingFile([samples.buffer], frames, rate, 'long.wav');
  const accepted = await startAnalysisWithinCap(app, long, {}, () => true);
  assert.equal(await terminal(app, accepted!.job_id), 'done');
  const kept = await context.store.sessionAudio(accepted!.job_id);
  const saved = (await context.store.getSessionRecord(accepted!.job_id)).provenance;
  assert.equal(saved.input_sha256, await hash(long));
  assert.equal(saved.stored_sha256, await hash(kept));
  assert.notEqual(saved.stored_sha256, saved.input_sha256);

  const {job_id: rerun} = await app.rerunSession(accepted!.job_id, {});
  assert.equal(await terminal(app, rerun), 'done');
  const again = (await context.store.getSessionRecord(rerun)).provenance;
  assert.deepEqual([again.input_sha256, again.stored_sha256], [await hash(long), await hash(kept)]);
  app.dispose(); context.store.close();
});

test('a rerun of a session saved before inputs were hashed records a null input hash and the analysed file', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'done');
  await transaction(context.store.database, ['sessions'], 'readwrite', async tx => {
    const row = await request<Record<string, Record<string, unknown>>>(tx.objectStore('sessions').get(id));
    delete row.provenance.input_sha256; delete row.provenance.stored_sha256; delete row.provenance.rerun_of;
    await request(tx.objectStore('sessions').put(row, id));
  });
  const {job_id: rerun} = await app.rerunSession(id, {});
  assert.equal(await terminal(app, rerun), 'done');
  const again = (await context.store.getSessionRecord(rerun)).provenance;
  assert.deepEqual([again.input_sha256, again.stored_sha256, again.rerun_of], [null, SOURCE_SHA256, id]);
  app.dispose(); context.store.close();
});

test('the analysis task carries the job hashes and runtime identity to the worker', async () => {
  const {context} = await setup();
  const sent: unknown[] = [];
  context.runtime.analyze = async task => { sent.push(task.provenance); return report; };
  const app = createBrowserApplication(context);
  const {job_id: id} = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'done');
  const {job_id: rerun} = await app.rerunSession(id, {});
  assert.equal(await terminal(app, rerun), 'done');
  const runtime = {kind: 'browser', runtime_id: 'test-runtime', runtime_manifest_sha256: '1'};
  assert.deepEqual(sent, [
    {input_sha256: SOURCE_SHA256, stored_sha256: null, rerun_of: null, runtime},
    {input_sha256: SOURCE_SHA256, stored_sha256: null, rerun_of: id, runtime},
  ]);
  app.dispose(); context.store.close();
});
