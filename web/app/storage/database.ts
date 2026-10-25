import { ApplicationError } from '../application/contracts';
import { storageError } from './blobs';
import { readableSummaryOf, STORE_NAMES } from './types';
import { currentSessionRow } from './session-provenance';
import type { LegacySessionRow } from './session-provenance';
import type { StoreName, StoredJob } from './types';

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
  const opening = factory.open(name, 5);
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
    const rewrite = (name: StoreName, change: (row: Record<string, unknown>) => Record<string, unknown> | null) => {
      const cursor = opening.transaction!.objectStore(name).openCursor();
      cursor.onsuccess = () => {
        const entry = cursor.result;
        if (!entry) return;
        const row = typeof entry.value === 'object' && entry.value !== null ? change(entry.value) : null;
        if (row) entry.update(row);
        entry.continue();
      };
    };
    const withAudioType = (row: Record<string, unknown>) => {
      if (event.oldVersion >= 2 || Object.hasOwn(row, 'audioType')) return null;
      return { ...row, audioType: row.audioId === null ? null : '' };
    };
    if (event.oldVersion < 2) rewrite('jobs', withAudioType);
    // ADR 0004: a session's provenance moves from beside its report into the report's provenance block.
    if (event.oldVersion < 5) {
      rewrite('sessions', original => {
        const row = withAudioType(original) ?? original;
        return Object.hasOwn(row, 'provenance') ? currentSessionRow(row as LegacySessionRow) : row === original ? null : row;
      });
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
