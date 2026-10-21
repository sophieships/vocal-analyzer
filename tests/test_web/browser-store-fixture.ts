import { IDBFactory } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import type { BlobRepository } from '../../web/app/storage/blobs';

export class MemoryBlobs implements BlobRepository {
  files = new Map<string, Blob>();
  quota = Infinity;
  async put(id: string, blob: Blob) {
    if (blob.size > this.quota) throw new DOMException('Full', 'QuotaExceededError');
    this.files.set(id, new Blob([blob]));
  }
  async get(id: string) { return this.files.get(id) ?? Promise.reject(new DOMException('Missing', 'NotFoundError')); }
  async remove(id: string) { this.files.delete(id); }
  async keys() { return [...this.files.keys()]; }
}

export async function setup() {
  const blobs = new MemoryBlobs();
  const indexedDB = new IDBFactory();
  let now = 1000;
  const options = { indexedDB, blobs, channel: null, locks: memoryLocks(), now: () => now };
  const store = await openBrowserStore(options);
  return { store, blobs, options, advance: (delta: number) => { now += delta; } };
}
