// The Recordings list's delete over the browser build's store (#1275): a Practice take's analysis
// goes with its practice record, which leaves a tombstone; a recording Practice did not save
// loses only itself. The installed build's requests are in tests/web_golden/studio_app_delete.mjs.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { browserPracticeRecords } from '../../web/app/adapters/browser-practice-records';
import { validate } from '../../web/app/application/contracts';
import { createSessionDeletes } from '../../web/app/studio/session-deletes';
import { setup } from './browser-store-fixture';
import { practiceRecord } from './practice-record-fixture';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
// pending-deletes builds its page-wide bar when it loads, so a page exists first.
const shell = new JSDOM('<body></body>', { url: 'http://localhost/#recordings' });
Object.assign(globalThis, { window: shell.window, document: shell.window.document });
async function pageDeletes() {
  const { createPendingDeletes } = await import('../../web/app/pending-deletes');
  return createPendingDeletes({
    window: shell.window as unknown as Window,
    document: shell.window.document,
    delayMs: 8000,
    setTimeout: () => null,
    clearTimeout() {},
    now: () => 0,
  });
}

const provenance = {
  settings: {},
  config: {},
  profile: {},
  runtime: { id: 'test', version: '1' },
  models: [],
};

test('deleting a Practice take in the browser build deletes its analysis and its practice record', async () => {
  const { store } = await setup();
  await store.createJob(
    { id: 'take-analysis', status: 'held', input: { record_id: 'take' } },
    new Blob(['a']),
    provenance
  );
  await store.createJob({ id: 'upload', status: 'held', input: {} }, new Blob(['b']), provenance);
  await store.createPracticeRecord(validate('PracticeRecord', practiceRecord('take')));
  const forgotten: string[] = [];
  const application = {
    ...browserPracticeRecords(async () => store),
    deleteSession: (id: string) => store.deleteSession(id),
  };
  const pendingDeletes = await pageDeletes();
  const deletes = createSessionDeletes({
    application,
    forgetTake: async (id) => {
      forgotten.push(id);
    },
    pendingDeletes,
    library: {
      labelOf: () => null,
      removeLocal() {},
      refresh: async () => {},
      undoInRow: () => undefined,
      rows: () => [],
      indexOf: () => -1,
    },
    notices: { problem: (title, caption) => assert.fail(title + ': ' + caption) },
    isOpen: () => false,
    deleted() {},
    openSession() {},
  });

  await deletes.now(['take-analysis']);
  assert.deepEqual(await application.listPracticeRecords(), { items: [], deleted_ids: ['take'] });
  await assert.rejects(store.getJobRecord('take-analysis'), { code: 'NOT_FOUND' });
  assert.deepEqual(forgotten, ['take']);

  await deletes.now(['upload']);
  await assert.rejects(store.getJobRecord('upload'), { code: 'NOT_FOUND' });
  assert.deepEqual((await application.listPracticeRecords()).deleted_ids, ['take']);
  assert.deepEqual(forgotten, ['take'], 'a recording with no record clears no take');
  store.close();
});
