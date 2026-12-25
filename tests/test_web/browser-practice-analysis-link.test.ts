// Which analysis a practice record opens after a restore brings back two made for it, as an
// installed backup holds when a re-run could not delete its source: the newest recording's, then
// the one analyzed last (web/app/storage/practice-records.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import { report, session, setup } from './browser-store-fixture';
import { practiceRecord } from './practice-record-fixture';
import { validate } from '../../web/app/application/contracts';
import { request, transaction } from '../../web/app/storage/database';
import { restoreArchive } from '../../web/app/storage/restore';
import type { StoredSession } from '../../web/app/storage/types';

// Each row is [id, recorded, analyzed]. The ids sort against the expected answer, "a-expected".
for (const [name, rows] of [
  [
    'the later analysis of one recording date',
    [
      ['b-other', '2026-10-28T20:14:00Z', '2026-10-28T20:15:00Z'],
      ['a-expected', '2026-10-28T20:14:00Z', '2026-10-30T19:55:00Z'],
    ],
  ],
  [
    'the newer recording, though the older one was analyzed last',
    [
      ['b-other', '2026-10-27T20:14:00Z', '2026-10-30T19:55:00Z'],
      ['a-expected', '2026-10-28T20:14:00Z', '2026-10-28T20:15:00Z'],
    ],
  ],
] as const)
  test(`a restored practice record opens ${name}`, async () => {
    const source = await setup();
    await source.store.createPracticeRecord(validate('PracticeRecord', practiceRecord('take')));
    await transaction(source.store.database, ['sessions'], 'readwrite', async (tx) => {
      for (const [id, timestamp, analyzed] of rows) {
        const result = { ...report, analysis: { ...report.analysis, timestamp: analyzed } };
        const row: StoredSession = {
          session: { ...session(id), timestamp, has_audio: false, result },
          audioId: null,
          audioType: null,
          models: [],
          recordId: 'take',
        };
        await request(tx.objectStore('sessions').put(row, id));
      }
    });
    const { store } = await setup();
    await restoreArchive(store, await source.store.exportArchive());
    source.store.close();
    assert.deepEqual(
      (await store.listPracticeRecords()).map((row) => [row.id, row.session_id]),
      [['take', 'a-expected']]
    );
    store.close();
  });
