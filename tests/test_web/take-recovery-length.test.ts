// The length recovery stores for a Practice take when the device clock changed during it.
import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { createTakeRecovery } from '../../web/app/application/take-recovery';
import { openTakeLog } from '../../web/app/storage/takes';
import { context, failOnTakeError, storage } from './take-context-fixture';

for (const [change, timed, stored] of [
  ["set back past the take's start", -22, 3],
  ['left alone', 3.012, 3.012],
] as const)
  test(`recovery stores the take's length when the clock was ${change}`, async (t) => {
    const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
    t.after(() => log.close());
    const { store, app } = await storage(t);
    const writer = await log.open(
      context(),
      { sampleRate: 44_100, maxSamples: 441_000, settings: {}, label: null },
      failOnTakeError
    );
    writer.append(new ArrayBuffer(3 * 44_100 * 2));
    // What Stop logged before the page closed: the length the clock gave a three-second take.
    await writer.update({
      practice: {
        duration_seconds: timed,
        percent_in_target: 40,
        target_low: 165,
        target_high: 255,
        scored_seconds: 2,
      },
    });
    await writer.close();
    const recovery = createTakeRecovery(
      log,
      async () => {
        await store.createJob(
          { id: 'recovered', status: 'held', input: { record_id: writer.id } },
          new Blob(['audio']),
          {
            settings: {},
            config: {},
            profile: {},
            runtime: { id: 'test', version: '1' },
            models: [],
          }
        );
        return { job_id: 'recovered' };
      },
      {
        ...app,
        async submitHeldJob(id) {
          await store.submitHeldJob(id);
          return { job_id: id };
        },
      }
    );
    await recovery.save(writer.id);

    const [record] = await store.listPracticeRecords();
    assert.equal(record.duration_seconds, stored);
    assert.equal(record.percent_in_target, 40);
    assert.equal(record.scored_seconds, 2);
  });
