import { ApplicationError } from '../application/contracts';

export interface BlobRepository {
  put(id: string, blob: Blob): Promise<void>;
  get(id: string): Promise<Blob>;
  remove(id: string): Promise<void>;
  keys(): Promise<string[]>;
}

export function storageError(error: unknown): never {
  if (error instanceof DOMException && error.name === 'QuotaExceededError') {
    throw new ApplicationError('STORAGE_QUOTA', 'Storage is full. Export recordings, then delete recordings or downloaded models to free space.');
  }
  throw error;
}

export async function openOpfsBlobs(name = 'vocal-analyzer'): Promise<BlobRepository> {
  if (!navigator.storage?.getDirectory) {
    throw new ApplicationError('STORAGE_UNAVAILABLE', 'This browser needs IndexedDB and Origin Private File System support.');
  }
  const root = await navigator.storage.getDirectory();
  const directory = await root.getDirectoryHandle(name, { create: true });
  function checkId(id: string): void {
    if (!/^[a-zA-Z0-9_-]{1,160}$/.test(id)) throw new ApplicationError('BLOB_ID_INVALID', 'Invalid storage artifact identity.');
  }
  return {
    async put(id, blob) {
      checkId(id);
      try {
        const handle = await directory.getFileHandle(id, { create: true });
        const writer = await handle.createWritable();
        await writer.write(blob);
        await writer.close();
      } catch (error) { storageError(error); }
    },
    async get(id) {
      checkId(id);
      const file = await (await directory.getFileHandle(id)).getFile();
      return file;
    },
    async remove(id) {
      checkId(id);
      try { await directory.removeEntry(id); }
      catch (error) {
        if (!(error instanceof DOMException && error.name === 'NotFoundError')) throw error;
      }
    },
    async keys() {
      const result: string[] = [];
      const iterable = directory as FileSystemDirectoryHandle & { keys(): AsyncIterableIterator<string> };
      for await (const key of iterable.keys()) result.push(key);
      return result;
    },
  };
}

export interface StorageUsage {
  usage: number | null;
  quota: number | null;
  persistence: 'persistent' | 'best-effort' | 'denied' | 'unavailable';
}
export async function storageUsage(requestPersistence = false): Promise<StorageUsage> {
  if (!navigator.storage) return { usage: null, quota: null, persistence: 'unavailable' };
  const estimate = await navigator.storage.estimate();
  const persistent = requestPersistence
    ? await navigator.storage.persist()
    : await navigator.storage.persisted();
  return {
    usage: estimate.usage ?? null,
    quota: estimate.quota ?? null,
    persistence: persistent ? 'persistent' : requestPersistence ? 'denied' : 'best-effort',
  };
}
