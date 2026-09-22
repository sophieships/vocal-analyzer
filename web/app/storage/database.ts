import { ApplicationError } from '../application/contracts';
import { storageError } from './blobs';

export const STORE_NAMES = ['sessions', 'jobs', 'tombstones', 'preferences', 'settings', 'models', 'staging'] as const;
export type StoreName = typeof STORE_NAMES[number];
export function request<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
export async function openDatabase(factory: IDBFactory, name: string): Promise<IDBDatabase> {
  const opening = factory.open(name, 1);
  opening.onupgradeneeded = () => {
    for (const store of STORE_NAMES) {
      if (!opening.result.objectStoreNames.contains(store)) opening.result.createObjectStore(store);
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
  db.onversionchange = () => db.close();
  return db;
}
export async function transaction<T>(
  db: IDBDatabase, names: StoreName[], mode: IDBTransactionMode,
  operation: (tx: IDBTransaction) => Promise<T>,
): Promise<T> {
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
