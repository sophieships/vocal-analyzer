// A session's edited transcript in the browser store: a rerun keeps it, the application's
// getSession returns it, and a .vab backup carries it.
import assert from 'node:assert/strict';
import test from 'node:test';
import { request, transaction } from '../../web/app/storage/database';
import type { StoredSession } from '../../web/app/storage/types';
import { provenance, rewriteArchive, saved, session, setup } from './browser-store-fixture';
import { setup as setupApplication, terminal } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';

const edited = {
  schema: 1 as const,
  edited_at: '2026-10-31T09:00:00+00:00',
  whisper_words: [{ text: 'hello', start: 0, end: 0.8 }],
  words: [{ text: 'hi', start: 0, end: 0.2 }, { text: 'there', start: 0.2, end: 0.8 }].map(word => ({ ...word, changed: true })),
  consumed_by: null,
};

type Store = Awaited<ReturnType<typeof setup>>['store'];

/** Gives saved session `id` the edited transcript above, as a later browser edit will. */
async function edit(store: Store, id: string): Promise<void> {
  await transaction(store.database, ['sessions'], 'readwrite', async tx => {
    const sessions = tx.objectStore('sessions');
    const row: StoredSession = await request(sessions.get(id));
    await request(sessions.put({ ...row, editedTranscript: edited }, id));
  });
}

test('a completed rerun keeps the edited transcript of the session it replaces', async () => {
  const { store } = await setup();
  await saved(store, 'source');
  await edit(store, 'source');
  await store.createJob({ id: 'rerun', status: 'queued' }, new Blob(['copy']), { ...provenance, rerun_of: 'source' });
  const claim = await store.claimJob('rerun', 'tab-a');

  assert.equal(await store.completeJob('rerun', claim!.generation, 'tab-a', session('rerun')), true);

  const row = await store.getSessionRecord('rerun');
  assert.deepEqual(row.editedTranscript?.words.map(word => word.text), ['hi', 'there']);
  assert.equal(row.recordId, undefined);
  store.close();
});

test('a backup carries the edited transcript and refuses a malformed one', async () => {
  const source = await setup();
  await saved(source.store, 'one');
  await edit(source.store, 'one');
  await saved(source.store, 'plain');
  const archive = await source.store.exportArchive();
  const target = await setup();

  assert.deepEqual(await target.store.importArchive(archive), { imported: 2, skipped: 0 });

  assert.deepEqual((await target.store.getSessionRecord('one')).editedTranscript, edited);
  assert.equal((await target.store.getSessionRecord('plain')).editedTranscript, undefined);
  const broken = await rewriteArchive(archive, manifest => {
    manifest.sessions.find((row: { session: { id: string } }) => row.session.id === 'one').editedTranscript.words[0].start = 'soon';
  });
  const empty = await setup();
  await assert.rejects(empty.store.importArchive(broken), /Invalid EditedTranscript: \/words\/0\/start must be number/);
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
  await edit(context.store, first.job_id);

  assert.deepEqual((await app.getSession(first.job_id)).edited_transcript, edited);
  assert.equal((await app.getSession(second.job_id)).edited_transcript, null);
  app.dispose(); context.store.close();
});
