// A session's edited transcript in the browser store: a rerun keeps it, the application's
// getSession returns it, and a .vab backup carries it.
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  provenance,
  rewriteArchive,
  saved,
  session,
  setup,
  restoredRecordings,
} from './browser-store-fixture';
import { setup as setupApplication, terminal } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import { restoreArchive } from '../../web/app/storage/restore';

const edited = {
  schema: 1 as const,
  edited_at: '2026-10-31T09:00:00+00:00',
  whisper_words: [{ text: 'hello', start: 0, end: 0.8 }],
  words: [
    { text: 'hi', start: 0, end: 0.2 },
    { text: 'there', start: 0.2, end: 0.8 },
  ].map((word) => ({ ...word, changed: true })),
  consumed_by: null,
};

test('a completed rerun keeps the edited transcript of the session it replaces', async () => {
  const { store } = await setup();
  await saved(store, 'source');
  await store.putEditedTranscript('source', edited);
  await store.createJob({ id: 'rerun', status: 'queued' }, new Blob(['copy']), {
    ...provenance,
    rerun_of: 'source',
  });
  const claim = await store.claimJob('rerun', 'tab-a');

  assert.equal(
    await store.completeJob('rerun', claim!.generation, 'tab-a', session('rerun')),
    true
  );

  const row = await store.getSessionRecord('rerun');
  assert.deepEqual(
    row.editedTranscript?.words.map((word) => word.text),
    ['hi', 'there']
  );
  assert.equal(row.recordId, undefined);
  store.close();
});

test('a backup carries the edited transcript and refuses a malformed one', async () => {
  const source = await setup();
  await saved(source.store, 'one');
  await source.store.putEditedTranscript('one', edited);
  await saved(source.store, 'plain');
  const archive = await source.store.exportArchive();
  const target = await setup();

  assert.deepEqual(await restoredRecordings(target.store, archive), { added: 2, skipped: 0 });

  assert.deepEqual((await target.store.getSessionRecord('one')).editedTranscript, edited);
  assert.equal((await target.store.getSessionRecord('plain')).editedTranscript, undefined);
  const broken = await rewriteArchive(archive, (manifest) => {
    const word = manifest.sessions.find((row) => row.session.id === 'one')?.editedTranscript
      ?.words[0];
    assert.ok(word);
    Object.assign(word, { start: 'soon' });
  });
  const empty = await setup();
  await assert.rejects(
    restoreArchive(empty.store, broken),
    /Invalid EditedTranscript: \/words\/0\/start must be number/
  );
  assert.deepEqual(await empty.store.listSessionIds(), []);
  for (const opened of [source, target, empty]) opened.store.close();
});

test('the session the application returns has its edited transcript, or null without one', async () => {
  const { context } = await setupApplication();
  const app = createBrowserApplication(context);
  const first = await app.startAnalysis(new File(['source'], 'a.wav', { type: 'audio/wav' }), {});
  const second = await app.startAnalysis(new File(['source'], 'b.wav', { type: 'audio/wav' }), {});
  assert.equal(await terminal(app, first.job_id), 'done');
  assert.equal(await terminal(app, second.job_id), 'done');
  await context.store.putEditedTranscript(first.job_id, edited);

  assert.deepEqual((await app.getSession(first.job_id)).edited_transcript, edited);
  assert.equal((await app.getSession(second.job_id)).edited_transcript, null);
  app.dispose();
  context.store.close();
});

test('an edit for a session that is gone is refused and stores nothing', async () => {
  const { store } = await setup();

  await assert.rejects(store.putEditedTranscript('gone', edited), { code: 'NOT_FOUND' });
  assert.deepEqual(await store.listSessionIds(), []);
  store.close();
});
