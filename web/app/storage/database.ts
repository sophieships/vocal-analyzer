import { ApplicationError } from '../application/contracts';
import { storageError } from './blobs';
import { RECORD_KEY_PREFIX, readableSummaryOf, STORE_NAMES } from './types';
import { currentSessionRow } from './session-provenance';
import type { LegacySessionRow } from './session-provenance';
import type { StoreName, StoredJob, StoredSession } from './types';

export function request<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
/** Every row of the jobs store except `null` rows, which a damaged database can hold and which carry no job. */
export async function jobRows(jobs: IDBObjectStore): Promise<StoredJob[]> {
  return (await request<Array<StoredJob | null>>(jobs.getAll())).filter((row): row is StoredJob => row !== null);
}
/**
 * Version 6 indexes each analysis by the practice record it was made for (#961): a job by its input's
 * `record_id`, a session by `recordId`. This pass fills those fields: a session takes its job's record
 * id, and an analysis an older practice record names by `session_id` takes that record's id when it
 * has none.
 */
async function indexAnalysesByRecord(tx: IDBTransaction): Promise<void> {
  const jobs = tx.objectStore('jobs'), sessions = tx.objectStore('sessions'), settings = tx.objectStore('settings');
  const named = new Map<string, string>();
  for (const key of await request(settings.getAllKeys())) {
    if (typeof key !== 'string' || !key.startsWith(RECORD_KEY_PREFIX.PracticeRecord)) continue;
    const record = await request(settings.get(key));
    if (typeof record?.session_id === 'string' && typeof record.id === 'string') named.set(record.session_id, record.id);
  }
  for (const [jobId, recordId] of named) {
    const row: StoredJob | undefined = await request(jobs.get(jobId));
    if (row && typeof row.job.input?.record_id !== 'string')
      await request(jobs.put({ ...row, job: { ...row.job, input: { ...row.job.input, record_id: recordId } } }, jobId));
  }
  for (const key of await request(sessions.getAllKeys())) {
    const job: StoredJob | undefined = await request(jobs.get(key));
    const recordId = job?.job.input?.record_id ?? named.get(String(key));
    if (typeof recordId !== 'string') continue;
    const row: StoredSession | undefined = await request(sessions.get(key));
    if (row) await request(sessions.put({ ...row, recordId }, key));
  }
}
export async function openDatabase(factory: IDBFactory, name: string): Promise<IDBDatabase> {
  const opening = factory.open(name, 6);
  opening.onupgradeneeded = event => {
    for (const store of STORE_NAMES) {
      if (!opening.result.objectStoreNames.contains(store)) opening.result.createObjectStore(store);
    }
    if (event.oldVersion < 4) {
      const cursor = opening.transaction!.objectStore('tombstones').openCursor();
      cursor.onsuccess = () => {
        const entry = cursor.result;
        if (!entry) return;
        if (Array.isArray(entry.key) && entry.key[0] === 'practice-record') {
          opening.transaction!.objectStore('practice_tombstones').put(entry.value, entry.key[1]);
          entry.delete();
        }
        entry.continue();
      };
    }
    // Each store's rows are rewritten by one cursor: a second cursor over the same store would read
    // rows as they were before the first one's updates and write them back over those updates.
    // A rewrite resolves when its cursor has passed the last row.
    const rewrites: Promise<void>[] = [];
    const rewrite = (name: StoreName, change: (row: Record<string, unknown>) => object | null) => {
      const cursor = opening.transaction!.objectStore(name).openCursor();
      rewrites.push(new Promise(resolve => {
        cursor.onsuccess = () => {
          const entry = cursor.result;
          if (!entry) return resolve();
          const row = typeof entry.value === 'object' && entry.value !== null ? change(entry.value) : null;
          if (row) entry.update(row);
          entry.continue();
        };
      }));
    };
    const withAudioType = (row: Record<string, unknown>) => {
      if (event.oldVersion >= 2 || Object.hasOwn(row, 'audioType')) return null;
      return { ...row, audioType: row.audioId === null ? null : '' };
    };
    if (event.oldVersion < 2) rewrite('jobs', withAudioType);
    // ADR 0004: a session's provenance moves from beside its report into the report's provenance block.
    if (event.oldVersion < 5) rewrite('sessions', row => currentSessionRow((withAudioType(row) ?? row) as LegacySessionRow, 'keep'));
    if (event.oldVersion < 6) {
      opening.transaction!.objectStore('jobs').createIndex('record_id', 'job.input.record_id');
      opening.transaction!.objectStore('sessions').createIndex('record_id', 'recordId');
      // The record pass reads and writes whole rows, so it starts once the rewrites have finished.
      void Promise.all(rewrites).then(() => indexAnalysesByRecord(opening.transaction!));
    }
    if (event.oldVersion < 3) {
      const summaries = opening.transaction!.objectStore('session_summaries');
      const cursor = opening.transaction!.objectStore('sessions').openCursor();
      cursor.onsuccess = () => {
        const entry = cursor.result;
        if (!entry) return;
        // A row that cannot be summarised gets its summary when the session list is next read.
        const summary = readableSummaryOf(entry.value);
        if (summary) summaries.put(summary, entry.primaryKey);
        entry.continue();
      };
    }
  };
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    let blocked = false;
    opening.onsuccess = () => {
      if (blocked) opening.result.close();
      else resolve(opening.result);
    };
    // A newer build has upgraded the database past the version this page knows; opening it changes nothing.
    opening.onerror = () => reject(opening.error?.name === 'VersionError'
      ? new ApplicationError('STORAGE_NEWER', 'This page is older than your saved data. Reload to get the current version.')
      : opening.error);
    opening.onblocked = () => {
      blocked = true;
      reject(new ApplicationError('STORAGE_BLOCKED', 'Close other Vocal Analyzer tabs, then reload to upgrade storage.'));
    };
  });
  db.onversionchange = () => { replaced.add(db); db.close(); };
  return db;
}
/** Connections closed because another tab opened a newer database version. */
const replaced = new WeakSet<IDBDatabase>();
export async function transaction<T, Name extends string = StoreName>(
  db: IDBDatabase, names: Name[], mode: IDBTransactionMode,
  operation: (tx: IDBTransaction) => Promise<T>,
): Promise<T> {
  if (replaced.has(db)) throw new ApplicationError('STORAGE_UPGRADED', 'Vocal Analyzer was updated in another tab. Reload this page to continue.');
  const tx = db.transaction(names, mode, { durability: mode === 'readwrite' ? 'strict' : 'default' });
  const finished = new Promise<void>((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onabort = () => reject(tx.error ?? new ApplicationError('STORAGE_ABORTED', 'Storage transaction was interrupted.'));
    tx.onerror = () => { /* onabort reports the transaction failure. */ };
  });
  try {
    const result = await operation(tx);
    await finished;
    return result;
  } catch (error) {
    try { tx.abort(); } catch { /* A failed request may already have aborted the transaction. */ }
    await finished.catch(() => undefined);
    storageError(error);
  }
}
