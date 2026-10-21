import { IDBFactory } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import type { BlobRepository } from '../../web/app/storage/blobs';
import { sha256 } from '../../web/app/storage/interchange';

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

export async function rewriteArchive(blob: Blob, change: (manifest: any) => void,
  encode: (manifest: any) => string = JSON.stringify): Promise<Blob> {
  const size = new DataView(await blob.slice(8, 12).arrayBuffer()).getUint32(0, false);
  const envelope = JSON.parse(await blob.slice(12, 12 + size).text());
  const manifest = JSON.parse(envelope.body);
  change(manifest);
  const body = encode(manifest);
  const next = new Blob([JSON.stringify({ body, sha256: await sha256(new Blob([body])) })]);
  const length = new Uint8Array(4);
  new DataView(length.buffer).setUint32(0, next.size, false);
  return new Blob(['VABAK001', length, next, blob.slice(12 + size)]);
}
