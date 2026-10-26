// Recovery of a Practice take through the installed app's HTTP operations. It runs only from
// tests/test_web/test_http_take_recovery.py, which serves the FastAPI app at VA_HTTP_ORIGIN and
// checks the server's job store and practice records after it.
import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { createHttpApplication } from '../../web/app/application/http';
import { practiceRecord } from '../../web/app/application/take-records';
import { openTakeLog } from '../../web/app/storage/takes';
import { createTakeRecovery } from '../../web/app/worker/take-recovery';
import { context } from './take-context-fixture';

const origin = process.env.VA_HTTP_ORIGIN;

test('installed app: saving a recovered take whose record was deleted leaves no analysis', { skip: !origin }, async t => {
  const requests: string[] = [];
  const app = createHttpApplication({
    fetch: async (input, init) => {
      requests.push(`${init?.method ?? 'GET'} ${String(input)}`);
      return fetch(origin + String(input), init);
    },
    eventSource: () => new EventTarget() as EventSource,
    webSocket: () => { throw new Error('Unexpected socket'); },
    origin: origin!,
    authKey: () => null,
    authError: () => null,
  });
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
  t.after(() => log.close());
  const writer = await log.open(context(), { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null }, assert.fail);
  writer.append(new ArrayBuffer(48000));
  await writer.close();
  // The take's record was saved, then deleted on Home, before the recovered take is saved.
  await app.createPracticeRecord(practiceRecord(context(), 3));
  await app.deletePracticeRecord('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c');
  requests.length = 0;

  const recovery = createTakeRecovery(log, (...args) => app.finalizeRecording(...args), app);
  await assert.rejects(recovery.save('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c'),
    { code: 'practice_record_deleted', status: 409, message: "This take's record was deleted — it can't be saved again." });
  assert.equal(requests.length, 3);
  assert.equal(requests[0], 'POST /api/v1/jobs');
  assert.equal(requests[1], 'POST /api/v1/practice-records');
  assert.match(requests[2], /^DELETE \/api\/v1\/sessions\/[^/]+$/);
  assert.deepEqual((await recovery.list()).map(take => [take.id, take.savable, take.deleted]), [['0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c', true, true]]);
  assert.equal((await recovery.file('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c')).size, 48044);

  await assert.rejects(recovery.save('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c'), { code: 'practice_record_deleted' });
  assert.equal(requests.length, 3);
  await recovery.discard('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c');
  assert.equal((await recovery.list()).length, 0);
});
