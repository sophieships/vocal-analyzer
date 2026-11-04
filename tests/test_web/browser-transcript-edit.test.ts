// Saving the person's words and re-analyzing with them through the browser application, as the
// installed PUT /sessions/{id}/transcript and rerun with transcript_source "edited" do. The
// runtime here stands in for the worker's Python rule; its tests are in test_browser_entry_provenance.py.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createBrowserApplication } from '../../web/app/application/browser';
import { editToAnalyze } from '../../web/app/application/browser-transcript';
import { ApplicationError, type Contracts } from '../../web/app/application/contracts';
import type { AnalysisTask, TranscriptEditInput } from '../../web/app/worker/scheduler';
import { agree, report, setup, terminal } from './browser-application-fixture';

type EditedTranscript = Contracts['EditedTranscript'];

/** What the Python rule makes of "hello world" (0-0.5 s, 0.6-1 s) typed as "hello there". */
const first: EditedTranscript = {
  schema: 1, edited_at: '2026-11-01T10:00:00+00:00', consumed_by: null,
  whisper_words: [{ text: 'hello', start: 0, end: 0.5 }, { text: 'world', start: 0.6, end: 1 }],
  words: [{ text: 'hello', start: 0, end: 0.5, changed: false }, { text: 'there', start: 0.6, end: 1, changed: true }],
};
const second: EditedTranscript = { ...first, edited_at: '2026-11-01T10:05:00+00:00',
  words: [{ text: 'hello', start: 0, end: 0.5, changed: false }, { text: 'friend', start: 0.6, end: 1, changed: true }] };

/** A browser application with one analysed recording; `answers` are the runtime's edits, in order. */
async function editing(answers: EditedTranscript[]) {
  const fixture = await setup();
  const inputs: TranscriptEditInput[] = [];
  fixture.context.editTranscript = async input => { inputs.push(structuredClone(input)); return answers.shift()!; };
  const app = createBrowserApplication(fixture.context);
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'take.wav', { type: 'audio/wav' }), {});
  assert.equal(await terminal(app, id), 'done');
  return { ...fixture, app, id, inputs };
}

/** The fixture runtime answering as the worker does for an analysis with edited words. */
function analysingWords(context: Awaited<ReturnType<typeof setup>>['context']): AnalysisTask[] {
  const tasks: AnalysisTask[] = [];
  context.runtime.analyze = async task => {
    tasks.push(task);
    return { ...report, provenance: { method_versions: task.editedTranscript ? { transcript_edit: '1' } : {}, analysis_settings: {},
      input_sha256: null, stored_sha256: null, rerun_of: task.provenance.rerun_of ?? undefined,
      runtime: { kind: 'browser', runtime_id: 'test-runtime', runtime_manifest_sha256: 'b'.repeat(64), application_sha256: 'c'.repeat(64) },
      profile: { key: 'feminine_reference', target_bands: {}, target_directions: {}, overrides: {} } } };
  };
  return tasks;
}

test('a save hands the runtime the session\'s report and words, and stores what it makes of them', async () => {
  const { app, id, inputs, context } = await editing([first]);
  const words = [{ text: 'hello' }, { text: 'there', start: 0.6, end: 1 }];

  const stored = await app.putSessionTranscript(id, words, agree);

  assert.deepEqual(inputs, [{ previous: null, result: (await context.store.getSession(id)).result, words }]);
  assert.deepEqual((await context.store.getSessionRecord(id)).editedTranscript, stored);
  assert.deepEqual((await app.getSession(id)).edited_transcript, stored);
  app.dispose(); context.store.close();
});

test('a later save hands the runtime the stored edit, whose Whisper words the rule keeps', async () => {
  const { app, id, inputs, context } = await editing([first, second]);
  await app.putSessionTranscript(id, [{ text: 'hello' }, { text: 'there' }], agree);

  await app.putSessionTranscript(id, [{ text: 'hello' }, { text: 'friend' }], agree);

  assert.deepEqual(inputs[1].previous, first);
  assert.equal((await context.store.getSessionRecord(id)).editedTranscript?.edited_at, '2026-11-01T10:05:00+00:00');
  app.dispose(); context.store.close();
});

test('a save that may not use the runtime stores nothing and rejects as cancelled', async () => {
  const { app, id, inputs, context } = await editing([first]);

  await assert.rejects(app.putSessionTranscript(id, [{ text: 'hello' }], async () => false), { code: 'CANCELLED' });

  assert.equal(inputs.length, 0);
  assert.equal((await context.store.getSessionRecord(id)).editedTranscript, undefined);
  app.dispose(); context.store.close();
});

test('a refused save keeps the stored edit and rejects with the runtime\'s error', async () => {
  const { app, id, context } = await editing([first]);
  await app.putSessionTranscript(id, [{ text: 'hello' }, { text: 'there' }], agree);
  context.editTranscript = async () => { throw Object.assign(new Error('each word must be non-empty text without spaces'), { code: 'validation_failed' }); };

  await assert.rejects(app.putSessionTranscript(id, [{ text: 'two words' }], agree), /without spaces/);

  assert.equal((await context.store.getSessionRecord(id)).editedTranscript?.edited_at, '2026-11-01T10:00:00+00:00');
  app.dispose(); context.store.close();
});

test('a re-analysis with the person\'s words analyses the stored edit and names itself in the carried edit', async () => {
  const { app, id, context } = await editing([first]);
  await app.putSessionTranscript(id, [{ text: 'hello' }, { text: 'there' }], agree);
  const tasks = analysingWords(context);

  const { job_id: rerun } = await app.rerunSession(id, {}, 'edited');

  assert.equal(await terminal(app, rerun), 'done');
  assert.deepEqual(tasks.map(task => task.editedTranscript?.words.map(word => word.text)), [['hello', 'there']]);
  assert.equal((await app.getJob(rerun)).input?.transcript_source, 'edited');
  // The fixture clock reads 1000 ms when the analysis takes the words.
  assert.deepEqual((await app.getSession(rerun)).edited_transcript?.consumed_by, { method_version: '1', job_id: rerun, at: '1970-01-01T00:00:01.000Z' });
  await assert.rejects(app.getSession(id), { code: 'NOT_FOUND' });
  app.dispose(); context.store.close();
});

test('an edit saved while the re-analysis runs is carried as it is, newer than the time the analysis took the words', async () => {
  const { app, id, context } = await editing([first, second]);
  await app.putSessionTranscript(id, [{ text: 'hello' }, { text: 'there' }], agree);
  const tasks = analysingWords(context);
  const analyze = context.runtime.analyze;
  context.runtime.analyze = async task => {
    await app.putSessionTranscript(id, [{ text: 'hello' }, { text: 'friend' }], agree);
    return analyze(task);
  };

  const { job_id: rerun } = await app.rerunSession(id, {}, 'edited');

  assert.equal(await terminal(app, rerun), 'done');
  assert.deepEqual(tasks.map(task => task.editedTranscript?.words.map(word => word.text)), [['hello', 'there']]);
  const carried = (await app.getSession(rerun)).edited_transcript;
  assert.deepEqual(carried?.words.map(word => word.text), ['hello', 'friend']);
  assert.equal(carried?.edited_at, '2026-11-01T10:05:00+00:00');
  assert.equal(carried?.consumed_by?.at, '1970-01-01T00:00:01.000Z');
  app.dispose(); context.store.close();
});

for (const [ending, stop] of [
  ['fails', async (context: Awaited<ReturnType<typeof setup>>['context']) => { context.runtime.analyze = async () => { throw new Error('The analysis stopped.'); }; }],
  ['is cancelled', async (context: Awaited<ReturnType<typeof setup>>['context']) => {
    context.runtime.analyze = (_task, _progress, signal) => new Promise((_resolve, reject) =>
      signal!.addEventListener('abort', () => reject(new ApplicationError('CANCELLED', 'Cancelled')), { once: true }));
  }],
] as const) {
  test(`a re-analysis with the person's words that ${ending} leaves the recording and its edit as they were`, async () => {
    const { app, id, context } = await editing([first]);
    const saved = await app.putSessionTranscript(id, [{ text: 'hello' }, { text: 'there' }], agree);
    await stop(context);

    const { job_id: rerun } = await app.rerunSession(id, {}, 'edited');
    const ended = terminal(app, rerun);
    if (ending === 'is cancelled') await app.cancelJob(rerun);

    assert.equal(await ended, 'error');
    assert.deepEqual((await app.getSession(id)).edited_transcript, saved);
    assert.equal(saved.consumed_by, null);
    await assert.rejects(app.getSession(rerun), { code: 'NOT_FOUND' });
    app.dispose(); context.store.close();
  });
}

test('a re-analysis with Whisper\'s words carries the edit unconsumed', async () => {
  const { app, id, context } = await editing([first]);
  await app.putSessionTranscript(id, [{ text: 'hello' }, { text: 'there' }], agree);
  const tasks = analysingWords(context);

  const { job_id: rerun } = await app.rerunSession(id, {});

  assert.equal(await terminal(app, rerun), 'done');
  assert.equal(tasks[0].editedTranscript, undefined);
  assert.equal((await app.getJob(rerun)).input?.transcript_source, 'whisper');
  assert.equal((await app.getSession(rerun)).edited_transcript?.consumed_by, null);
  app.dispose(); context.store.close();
});

test('a re-analysis with edited words of a recording without an edit fails as the route does', async () => {
  const { app, id, context } = await editing([]);

  await assert.rejects(app.rerunSession(id, {}, 'edited'),
    { code: 'validation_failed', status: 422, message: 'This recording has no edited transcript to analyze with.' });

  assert.equal((await app.listSessions()).items.length, 1);
  app.dispose(); context.store.close();
});

test('an analysis with edited words whose source session is gone by the time it runs fails as the route does', async () => {
  const { context } = await setup();
  const job: Contracts['Job'] = { id: 'rerun', status: 'queued', input: { settings: {}, transcript_source: 'edited' } };

  await assert.rejects(editToAnalyze(context.store, job, 'deleted-source'), { code: 'validation_failed', status: 422 });
  assert.equal(await editToAnalyze(context.store, { ...job, input: { settings: {}, transcript_source: 'whisper' } }, 'deleted-source'), undefined);
  context.store.close();
});
