import { ApplicationError } from '../application/contracts';
import { sha256Hex } from '../application/sha256';

export interface BlobRepository {
  put(id: string, blob: Blob): Promise<void>;
  get(id: string): Promise<Blob>;
  remove(id: string): Promise<void>;
  keys(): Promise<string[]>;
}

export function storageError(error: unknown): never {
  if (error instanceof DOMException && error.name === 'QuotaExceededError') {
    throw new ApplicationError(
      'STORAGE_QUOTA',
      'Storage is full. Export recordings, then delete recordings or downloaded models to free space.'
    );
  }
  if (error instanceof DOMException && error.name === 'SecurityError') {
    throw new ApplicationError(
      'STORAGE_UNAVAILABLE',
      'This browser window does not allow Vocal Analyzer to save files. Private browsing blocks storage in some browsers; open Vocal Analyzer in a normal window.'
    );
  }
  throw error;
}

export async function openOpfsBlobs(name = 'vocal-analyzer'): Promise<BlobRepository> {
  if (!navigator.storage?.getDirectory) {
    throw new ApplicationError(
      'STORAGE_UNAVAILABLE',
      'This browser needs IndexedDB and Origin Private File System support.'
    );
  }
  let directory: FileSystemDirectoryHandle;
  try {
    const root = await navigator.storage.getDirectory();
    directory = await root.getDirectoryHandle(name, { create: true });
    // Recordings are written with writable streams. Check that this browser provides and permits
    // them before any recording depends on it; the check file stays outside the recordings directory.
    const check = await root.getFileHandle(`${name}.write-check`, { create: true });
    if (typeof check.createWritable !== 'function') {
      throw new ApplicationError(
        'STORAGE_UNAVAILABLE',
        'This browser cannot save recordings because it does not support writing files to its private storage. Use a current version of Chrome, Edge, Firefox or Safari.'
      );
    }
    await (await check.createWritable()).close();
  } catch (error) {
    storageError(error);
  }
  function checkId(id: string): void {
    if (!/^[a-zA-Z0-9_-]{1,160}$/.test(id))
      throw new ApplicationError('BLOB_ID_INVALID', 'Invalid storage artifact identity.');
  }
  return {
    async put(id, blob) {
      checkId(id);
      try {
        const handle = await directory.getFileHandle(id, { create: true });
        const writer = await handle.createWritable();
        await writer.write(blob);
        await writer.close();
      } catch (error) {
        storageError(error);
      }
    },
    async get(id) {
      checkId(id);
      const file = await (await directory.getFileHandle(id)).getFile();
      return file;
    },
    async remove(id) {
      checkId(id);
      try {
        await directory.removeEntry(id);
      } catch (error) {
        if (!(error instanceof DOMException && error.name === 'NotFoundError')) throw error;
      }
    },
    async keys() {
      const result: string[] = [];
      const iterable = directory as FileSystemDirectoryHandle & {
        keys(): AsyncIterableIterator<string>;
      };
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

export async function sha256(blob: Blob): Promise<string> {
  return sha256Hex(new Uint8Array(await blob.arrayBuffer()));
}
