/*
 * Practice records in the browser store: one settings row per record, keyed by id, so two tabs
 * saving different takes never rewrite each other's rows.
 */
import { validate } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { request, transaction } from './database';
import { validateJson } from './interchange';
import type { BrowserStore } from './store';
import { normalizePracticeRecord, tombstoneKey } from './types';

export async function createPracticeRecord(store: BrowserStore, record: Contracts['PracticeRecord']): Promise<Contracts['PracticeRecord']> {
  validateJson(record);
  record = structuredClone(normalizePracticeRecord(validate('PracticeRecord', record)));
  const saved = await transaction(store.database, ['settings'], 'readwrite', async tx => {
    const settings = tx.objectStore('settings');
    const key = `practice-record:${record.id}`;
    const existing = await request(settings.get(key));
    if (existing) return normalizePracticeRecord(existing);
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
