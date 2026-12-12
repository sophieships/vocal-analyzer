import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { createBrowserApplication } from '../../web/app/application/browser';
import { validate } from '../../web/app/application/contracts';
import { parseWorkerEvent } from '../../web/app/application/worker-protocol';
import { request, transaction } from '../../web/app/storage/database';
import { restoreArchive } from '../../web/app/storage/restore';
import { openBrowserStore } from '../../web/app/storage/store';
import { summaryOf, type SessionRow, type StoredSessionSummary } from '../../web/app/storage/types';
import { reportTransport } from '../../web/app/worker/report-transport';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import { setup as application, terminal } from './browser-application-fixture';
import { MemoryBlobs, provenance, report, session, setup } from './browser-store-fixture';
import { FakeWorker } from './browser-worker-fixture';

test('a three-minute report crosses the worker boundary and commits without reading or cloning its tracks', async (t) => {
  const speech = validate(
    'AnalysisReport',
    JSON.parse(readFileSync('tests/fixtures/web/speech_report.json', 'utf8'))
  );
  const large = {
    ...speech,
    runtime_sha256: 'b'.repeat(64),
    analysis: {
      ...speech.analysis,
      audio_info: { ...speech.analysis.audio_info, duration_seconds: 180 },
    },
    timeline: {
      ...speech.timeline!,
      duration: 180,
      waveform_samples: new Array<number>(180 * 4000).fill(0.123456),
    },
  };
  const { context } = await application();
  context.identity.version = 'a'.repeat(64);
  const store = context.store;
  class ReportWorker extends FakeWorker {
    override postMessage(message: unknown) {
      super.postMessage(message);
      const { jobId } = this.messages[0].request;
      const transfer = reportTransport(jobId, large);
      assert.ok(transfer.reportBlob instanceof Blob);
      assert.ok(transfer.reportBlob.size > 6_000_000);
      assert.equal(transfer.reportBlob.type, 'application/json');
      assert.equal(transfer.result.timeline, undefined);
      assert.equal(transfer.result.transcript, undefined);
      assert.equal(transfer.result.analysis.formants.per_vowel, undefined);
      assert.ok(JSON.stringify(transfer.result).length < 10000);
      this.event({ type: 'result', heapBytes: 1, ...structuredClone(transfer) });
    }
  }
  context.runtime = new BrowserAnalysisRuntime({
    manifestUrl: 'https://example.test/runtime.json',
    createWorker: () => new ReportWorker(),
  });
  const app = createBrowserApplication(context);
  t.after(() => {
    app.dispose();
    store.close();
  });
  const text = t.mock.method(Blob.prototype, 'text');
  const clone = t.mock.method(globalThis, 'structuredClone');
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  const status = await terminal(app, id);
  assert.equal(status, 'done', (await store.getJob(id, false)).error?.message);
  const [summary] = (await app.listSessions()).items;
  assert.equal(summary.duration_seconds, 180);
  assert.equal(summary.headlines?.f0, speech.metrics?.find((metric) => metric.key === 'f0')?.value);
  await app.getExercises();
  await store.sessionAudio(id);
  assert.equal(text.mock.callCount(), 0);
  text.mock.restore();
  clone.mock.restore();
  for (const {
    arguments: [value],
  } of clone.mock.calls)
    assert.ok(!JSON.stringify(value)?.includes('waveform_samples'));
  const raw = await store.read<SessionRow>('sessions', id);
  assert.ok(raw?.session.result instanceof Blob);
  assert.equal(await raw.session.result.text(), JSON.stringify(large));
  assert.ok(!('result' in (await store.getJobRecord(id)).job));
  assert.deepEqual((await store.getSession(id)).result, large);
  assert.deepEqual((await app.getJob(id)).result, large);
  const presented = validate('Session', await app.getSession(id));
  assert.deepEqual(presented.result?.analysis.formants, speech.analysis.formants);
  assert.deepEqual(presented.result?.transcript, speech.transcript);
});

test('the v2 envelope rejects bad report attachment metadata and still validates legacy results', () => {
  const event = {
    version: 2,
    type: 'result',
    jobId: 'job',
    requestId: 'request',
    generation: 2,
    heapBytes: 0,
    ...reportTransport('job', report),
  };
  assert.equal(parseWorkerEvent(event).type, 'result');
  for (const change of [
    { reportBlob: {} },
    { reportBlob: new Blob(['{}'], { type: 'application/json' }) },
    { artifacts: [] },
    { jobId: 'other' },
    { version: 1 },
    { result: { analysis: {} } },
  ])
    assert.throws(() => parseWorkerEvent({ ...event, ...change }), { code: 'CONTRACT_INVALID' });
  const { reportBlob: _, ...legacy } = event;
  assert.throws(() => parseWorkerEvent(legacy), { code: 'CONTRACT_INVALID' });
  assert.equal(parseWorkerEvent({ ...legacy, result: report, artifacts: [] }).type, 'result');
  assert.throws(() => reportTransport('job', { ...report, timeline: 'bad' }), {
    code: 'CONTRACT_INVALID',
  });
});

test('upgrading version 6 preserves legacy objects and restoring the same backup writes a Blob', async (t) => {
  const indexedDB = new IDBFactory();
  const opening = indexedDB.open('vocal-analyzer', 6);
  const original = { ...session('legacy'), has_audio: false };
  opening.onupgradeneeded = () => {
    const sessions = opening.result.createObjectStore('sessions');
    sessions.createIndex('record_id', 'recordId');
    opening.result.createObjectStore('jobs').createIndex('record_id', 'job.input.record_id');
    sessions.add({ session: original, audioId: null, audioType: null, models: [] }, original.id);
  };
  (await request(opening)).close();
  const source = await openBrowserStore({ indexedDB, blobs: new MemoryBlobs(), channel: null });
  const { store } = await setup();
  t.after(() => {
    source.close();
    store.close();
  });
  assert.equal(source.database.version, 7);
  assert.deepEqual(await source.getSession(original.id), original);
  assert.deepEqual(
    (await source.read<SessionRow>('sessions', original.id))?.session.result,
    report
  );
  const backup = await source.exportArchive();
  await restoreArchive(store, backup);
  const row = await store.read<SessionRow>('sessions', original.id);
  assert.ok(row?.session.result instanceof Blob);
  assert.deepEqual(await store.getSession(original.id), original);
  assert.deepEqual(await (await store.exportArchive()).arrayBuffer(), await backup.arrayBuffer());
  for (const invalid of ['{', 'null', '{"analysis":{}}']) {
    await transaction(store.database, ['sessions'], 'readwrite', async (tx) => {
      row.session.result = new Blob([invalid], { type: 'application/json' });
      await request(tx.objectStore('sessions').put(row, original.id));
    });
    await assert.rejects(store.getSession(original.id), { code: 'CONTRACT_INVALID' });
    await assert.rejects(store.exportArchive(), { code: 'CONTRACT_INVALID' });
  }
});

test('v7 compacts completed jobs and summaries while keeping passage comparisons through a Blob rerun', async (t) => {
  const reading = validate('AnalysisReport', {
    ...report,
    reading_vowels: {
      goal_profile: 'feminine_reference',
      vowels: { AE1: [500, 1500, 2500], IY1: [400, 1700, 2700], OW1: [480, 1450, 2400] },
      passage_id: 'standard',
      token_count: 6,
      formant_mode: 'both',
      max_formant_hz: 4500,
      optimize_formant_ceiling: false,
      method_versions: { formants: '4', reading_vowels: '2', ctc_wav2vec2: '2' },
    },
  }).reading_vowels!;
  const result = { ...report, reading_vowels: reading };
  const indexedDB = new IDBFactory();
  const opening = indexedDB.open('vocal-analyzer', 6);
  opening.onupgradeneeded = () => {
    const sessions = opening.result.createObjectStore('sessions');
    sessions.createIndex('record_id', 'recordId');
    const summaries = opening.result.createObjectStore('session_summaries');
    const jobs = opening.result.createObjectStore('jobs');
    jobs.createIndex('record_id', 'job.input.record_id');
    for (const [day, id] of ['a', 'b', 'c', 'd'].entries()) {
      const take = { ...session(id), timestamp: `2026-09-0${day + 1}T00:00:00Z`, result };
      sessions.add({ session: take, audioId: id, audioType: 'audio/wav', models: [] }, id);
      summaries.add({ ...summaryOf(take), analysis: result.analysis, reading }, id);
    }
    for (const sessionId of ['d', 'missing']) {
      const id = 'job-' + sessionId;
      jobs.add({ job: { id, status: 'done', result }, sessionId, provenance }, id);
    }
  };
  (await request(opening)).close();
  const { context, options, files } = await application();
  context.store.close();
  files.set('d', new Blob(['source']));
  const store = await openBrowserStore({ ...options, indexedDB });
  t.after(() => store.close());
  assert.equal(store.database.version, 7);
  assert.ok(!('result' in (await store.getJobRecord('job-d')).job));
  assert.deepEqual((await store.getJob('job-d')).result, result);
  assert.deepEqual((await store.getJob('job-missing')).result, result);
  const compact = await store.read<StoredSessionSummary>('session_summaries', 'a');
  assert.ok(compact?.analysis);
  assert.ok(!('spectral_tilt' in compact.analysis));
  assert.deepEqual(compact.reading, reading);
  await store.putSetting('app-config', {
    goal_profile: reading.goal_profile,
    goal_profile_chosen: true,
    goal_set_at: 1,
  });
  class RerunWorker extends FakeWorker {
    override postMessage(message: unknown) {
      super.postMessage(message);
      const { request, previousReading } = this.messages[0];
      this.event({
        type: 'result',
        heapBytes: 1,
        ...reportTransport(request.jobId, report, previousReading),
      });
    }
  }
  const app = createBrowserApplication({
    ...context,
    store,
    identity: { ...context.identity, version: 'a'.repeat(64) },
    runtime: new BrowserAnalysisRuntime({
      manifestUrl: 'https://example.test/runtime.json',
      createWorker: () => new RerunWorker(),
    }),
  });
  t.after(() => app.dispose());
  const baseline = (await app.getSession('d')).result?.vowel_baseline;
  assert.equal(baseline?.status, 'comparison');
  assert.equal(baseline.matched.length, 3);
  const { job_id } = await app.rerunSession('d', {});
  assert.equal(await terminal(app, job_id), 'done');
  assert.deepEqual((await store.getSession(job_id)).result?.reading_vowels, reading);
  assert.deepEqual((await app.getSession(job_id)).result?.vowel_baseline, baseline);
  assert.deepEqual(
    (await store.read<StoredSessionSummary>('session_summaries', job_id))?.reading,
    reading
  );
});
