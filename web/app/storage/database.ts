import { ApplicationError } from '../application/contracts';
import { storageError } from './blobs';
import { readableSummaryOf } from './types';
import type { StoredJob } from './types';

export const STORE_NAMES = ['sessions', 'session_summaries', 'jobs', 'tombstones', 'practice_tombstones', 'preferences', 'settings', 'models', 'staging'] as const;
export type StoreName = typeof STORE_NAMES[number];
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
export async function openDatabase(factory: IDBFactory, name: string): Promise<IDBDatabase> {
  const opening = factory.open(name, 4);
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
    if (event.oldVersion < 2) {
      for (const name of ['sessions', 'jobs']) {
        const cursor = opening.transaction!.objectStore(name).openCursor();
        cursor.onsuccess = () => {
          const entry = cursor.result;
          if (!entry) return;
          const row = entry.value;
          if (typeof row === 'object' && row !== null && !Object.hasOwn(row, 'audioType')) {
            row.audioType = row.audioId === null ? null : '';
            entry.update(row);
          }
          entry.continue();
        };
      }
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
    opening.onerror = () => reject(opening.error);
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
