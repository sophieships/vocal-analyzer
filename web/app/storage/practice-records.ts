/*
 * Practice records in the browser store: one settings row per record, keyed by id, so two tabs
 * saving different takes never rewrite each other's rows.
 */
import { ApplicationError, validate } from '../application/contracts';
import { canonicalDefinition } from '../application/targets';
import type { Contracts } from '../application/contracts';
import { request, transaction } from './database';
import { validateJson } from './interchange';
import type { BrowserStore } from './store';
import { normalizePracticeRecord, tombstoneKey } from './types';

/** The client-supplied take, without the id, the stamp, the retention count and the analysis link. */
function take({ id: _id, timestamp: _timestamp, retention_dropped_count: _dropped, session_id: _session, ...payload }: Contracts['PracticeRecord']): string {
  return canonicalDefinition(payload);
}

/** An honest retry carries the stored take; its analysis link may have expired, but it names no other analysis. */
function isRetry(stored: Contracts['PracticeRecord'], record: Contracts['PracticeRecord']): boolean {
  return (record.session_id == null || record.session_id === stored.session_id) && take(stored) === take(record);
}

export async function createPracticeRecord(store: BrowserStore, record: Contracts['PracticeRecord']): Promise<Contracts['PracticeRecord']> {
  validateJson(record);
  record = structuredClone(normalizePracticeRecord(validate('PracticeRecord', record)));
  const saved = await transaction(store.database, ['settings'], 'readwrite', async tx => {
    const settings = tx.objectStore('settings');
    const key = `practice-record:${record.id}`;
    const existing = await request(settings.get(key));
    if (existing) {
      // A retry of a lost save carries the same take; a different take under the same id would vanish.
      const stored = normalizePracticeRecord(existing);
      if (!isRetry(stored, record)) throw new ApplicationError('PRACTICE_RECORD_CONFLICT', `Practice record ${record.id} already holds a different take.`, 409);
      return stored;
    }
    await request(settings.add(record, key));
    return record;
  });
  store.changed({ kind: 'settings', id: `practice-record:${record.id}` });
  return saved;
}

export async function listPracticeRecords(store: BrowserStore): Promise<Contracts['PracticeRecord'][]> {
  return transaction(store.database, ['settings'], 'readonly', async tx => {
    const settings = tx.objectStore('settings');
    const keys = await request(settings.getAllKeys());
    const records: Contracts['PracticeRecord'][] = [];
    for (const key of keys) {
      if (typeof key === 'string' && key.startsWith('practice-record:')) {
        records.push(normalizePracticeRecord(await request(settings.get(key))));
      }
    }
    return records.sort((a, b) => b.timestamp.localeCompare(a.timestamp) || a.id.localeCompare(b.id));
  });
}

export async function deletePracticeRecord(store: BrowserStore, id: string): Promise<void> {
  await transaction(store.database, ['settings', 'tombstones'], 'readwrite', async tx => {
    await request(tx.objectStore('tombstones').put({ deletedAt: store.now() }, tombstoneKey.practiceRecord(id)));
    await request(tx.objectStore('settings').delete(`practice-record:${id}`));
  });
  store.changed({ kind: 'settings', id: `practice-record:${id}` });
}
