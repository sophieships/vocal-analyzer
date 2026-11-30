import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { report, setup } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import {
  ANALYSIS_MAX_SECONDS,
  startAnalysisWithinCap,
} from '../../web/app/application/audio-length';
import { recordingFile } from '../../web/app/application/wav';
import { request, transaction } from '../../web/app/storage/database';
import type { AnalysisTask } from '../../web/app/worker/scheduler';

const hash = async (blob: Blob) =>
  createHash('sha256')
    .update(new Uint8Array(await blob.arrayBuffer()))
    .digest('hex');
// sha256 of the six bytes "source", which the fixture runtime expects every analyzed file to hold.
const SOURCE_SHA256 = '41cf6794ba4200b839c53531555f0f3998df4cbb01a4d5cb0b94e3ca5e23947d';

function terminal(app: ReturnType<typeof createBrowserApplication>, id: string): Promise<string> {
  return new Promise((resolve) => {
    const subscription = app.watchJob(id, (event) => {
      if (event.type === 'done' || event.type === 'error') {
        subscription.close();
        resolve(event.type);
      }
    });
  });
}

const runtime = { kind: 'browser', runtime_id: 'test-runtime', runtime_manifest_sha256: '1' };

/** The fixture runtime answering as the worker does: the report's provenance block carries the task's hashes. */
function stampingRuntime(
  context: Awaited<ReturnType<typeof setup>>['context']
): Array<AnalysisTask['provenance']> {
  const sent: Array<AnalysisTask['provenance']> = [];
  context.runtime.analyze = async (task) => {
    sent.push(task.provenance);
    const { input_sha256, stored_sha256, rerun_of } = task.provenance;
    return {
      ...report,
      provenance: {
        method_versions: {},
        analysis_settings: {},
        input_sha256,
        stored_sha256,
        ...(rerun_of ? { rerun_of } : {}),
        runtime: {
          kind: 'browser',
          runtime_id: 'test-runtime',
          runtime_manifest_sha256: 'b'.repeat(64),
          application_sha256: 'c'.repeat(64),
        },
        profile: {
          key: 'feminine_reference',
          target_bands: {},
          target_directions: {},
          overrides: {},
        },
      },
    };
  };
  return sent;
}

test('an upload sends the sha256 of its bytes to the worker, and a rerun keeps it and names the session it reruns', async () => {
  const { context } = await setup();
  const sent = stampingRuntime(context);
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, id), 'done');
  const { job_id: rerun } = await app.rerunSession(id, { adaptive_pitch: false });
  assert.equal(await terminal(app, rerun), 'done');
  assert.deepEqual(sent, [
    { input_sha256: SOURCE_SHA256, stored_sha256: null, rerun_of: null, runtime },
    { input_sha256: SOURCE_SHA256, stored_sha256: null, rerun_of: id, runtime },
  ]);
  app.dispose();
  context.store.close();
});

test('a held take records its hash when it is saved, before it is analyzed', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.finalizeRecording(new File(['source'], 'take.wav'), {}, 'hold');
  const row = await transaction(context.store.database, ['jobs'], 'readonly', async (tx) =>
    request(tx.objectStore('jobs').get(id))
  );
  assert.ok(row);
  assert.equal(row.provenance.input_sha256, SOURCE_SHA256);
  assert.equal(row.provenance.stored_sha256, null);
  app.dispose();
  context.store.close();
});

test('an over-length upload cut to the cap sends the original file as its input and the cut file as stored, through a rerun too', async () => {
  const { context } = await setup();
  const sent = stampingRuntime(context);
  const app = createBrowserApplication(context);
  const rate = 8000;
  const frames = (ANALYSIS_MAX_SECONDS + 30) * rate;
  const samples = Int16Array.from({ length: frames }, (_, i) => i % 7);
  const long = recordingFile([samples.buffer], frames, rate, 'long.wav');
  const accepted = await startAnalysisWithinCap(app, long, {}, async () => true);
  assert.equal(await terminal(app, accepted!.job_id), 'done');
  const kept = await hash(await context.store.sessionAudio(accepted!.job_id));
  const { job_id: rerun } = await app.rerunSession(accepted!.job_id, {});
  assert.equal(await terminal(app, rerun), 'done');
  assert.notEqual(kept, await hash(long));
  assert.deepEqual(
    sent.map((task) => [task.input_sha256, task.stored_sha256]),
    [
      [await hash(long), kept],
      [await hash(long), kept],
    ]
  );
  app.dispose();
  context.store.close();
});

test('a rerun of a session whose report has no provenance block sends null for both hashes', async () => {
  const { context } = await setup();
  context.runtime.analyze = async () => report;
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'done');
  const sent = stampingRuntime(context);
  const { job_id: rerun } = await app.rerunSession(id, {});
  assert.equal(await terminal(app, rerun), 'done');
  assert.deepEqual(sent, [{ input_sha256: null, stored_sha256: null, rerun_of: id, runtime }]);
  app.dispose();
  context.store.close();
});

test('a held job run after a runtime update names the runtime that runs it', async () => {
  const { context } = await setup();
  const sent = stampingRuntime(context);
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.finalizeRecording(new File(['source'], 'take.wav'), {}, 'hold');
  context.identity = { id: 'updated-runtime', version: '2' };
  await app.submitHeldJob(id);
  assert.equal(await terminal(app, id), 'done');
  assert.deepEqual(
    sent.map((task) => task.runtime),
    [{ kind: 'browser', runtime_id: 'updated-runtime', runtime_manifest_sha256: '2' }]
  );
  app.dispose();
  context.store.close();
});
