/*
 * Practice records in the browser store: one settings row per record, keyed by id, so two tabs
 * saving different takes never rewrite each other's rows.
 */
import { ApplicationError, validate } from '../application/contracts';
import { canonicalDefinition } from '../application/targets';
import type { Contracts } from '../application/contracts';
import { request, transaction } from './database';
import { validateJson } from './interchange';
import type { BrowserStore } from './types';
import { RECORD_KEY_PREFIX, normalizePracticeRecord } from './types';

/** The client-supplied take, without the id, the stamp, the retention count and the analysis link. */
function take({ id: _id, timestamp: _timestamp, retention_dropped_count: _dropped, session_id: _session, ...payload }: Contracts['PracticeRecord']): string {
  return canonicalDefinition(payload);
}

/** An honest retry carries the stored take, whatever analysis it links to. */
function sameTake(stored: Contracts['PracticeRecord'], record: Contracts['PracticeRecord']): boolean {
  return take(stored) === take(record);
}

/** Whether `sessionId` names an analysis made for the stored take, so a retry naming it is honest. */
async function analysisOf(store: BrowserStore, tx: IDBTransaction, stored: Contracts['PracticeRecord'], sessionId: string): Promise<boolean> {
  const analysis = await store.findAnalysis(tx, sessionId);
  return !!analysis && 'job' in analysis && analysis.job.input?.record_id === stored.id;
}

function conflict(id: string): ApplicationError {
  return new ApplicationError('PRACTICE_RECORD_CONFLICT', `Practice record ${id} already holds a different take.`, 409);
}

export async function createPracticeRecord(store: BrowserStore, record: Contracts['PracticeRecord']): Promise<Contracts['PracticeRecord']> {
  validateJson(record);
  record = structuredClone(normalizePracticeRecord(validate('PracticeRecord', record)));
  // A take context names the practice record it belongs to.
  if (record.context && record.context.record_id !== record.id) {
    throw new ApplicationError('CONTRACT_INVALID', `Practice record ${record.id} carries the take context of ${record.context.record_id}.`, 422);
  }
  const key = RECORD_KEY_PREFIX.PracticeRecord + record.id;
  const saved = await transaction(store.database, ['settings', 'jobs', 'sessions', 'practice_tombstones'], 'readwrite', async tx => {
    if (await request(tx.objectStore('practice_tombstones').get(record.id)))
      throw new ApplicationError('practice_record_deleted', 'This practice record was deleted.', 409);
    const settings = tx.objectStore('settings');
    const existing = await request(settings.get(key));
    if (existing) {
      // A retry of a lost save carries the same take; a different take under the same id would vanish.
      const stored = normalizePracticeRecord(existing);
      if (!sameTake(stored, record)) throw conflict(record.id);
      if (record.session_id == null || record.session_id === stored.session_id) return stored;
      if (!await analysisOf(store, tx, stored, record.session_id)) throw conflict(record.id);
      // The stored link wins while its analysis exists; a retry repairs only a dead link.
      if (await store.findAnalysis(tx, stored.session_id)) return stored;
      // Only the link changes: the stored row keeps every detail as it was written.
      existing.session_id = record.session_id;
      await request(settings.put(existing, key));
      return normalizePracticeRecord(existing);
    }
    await request(settings.add(record, key));
    return record;
  });
  store.changed({ kind: 'settings', id: key });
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

export async function deletedPracticeRecordIds(store: BrowserStore): Promise<string[]> {
  return transaction(store.database, ['practice_tombstones'], 'readonly', async tx =>
    (await request(tx.objectStore('practice_tombstones').getAllKeys())).map(String));
}

export async function deletePracticeRecord(store: BrowserStore, id: string): Promise<void> {
  await transaction(store.database, ['settings', 'practice_tombstones'], 'readwrite', async tx => {
    if (!await request(tx.objectStore('settings').get(RECORD_KEY_PREFIX.PracticeRecord + id)))
      throw new ApplicationError('practice_record_not_found', 'Practice record not found', 404);
    await request(tx.objectStore('practice_tombstones').put({ deletedAt: store.now() }, id));
    await request(tx.objectStore('settings').delete(RECORD_KEY_PREFIX.PracticeRecord + id));
  });
  store.changed({ kind: 'settings', id: `practice-record:${id}` });
}
