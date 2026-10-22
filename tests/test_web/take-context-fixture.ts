import type { TestContext } from 'node:test';
import { IDBFactory, IDBKeyRange } from 'fake-indexeddb';
import { validate } from '../../web/app/application/contracts';
import { createBrowserApplication } from '../../web/app/application/browser';
import { openBrowserStore } from '../../web/app/storage/store';
import fixture from '../fixtures/web/take_context.json';

Object.assign(globalThis, { IDBKeyRange });
export const context = () => structuredClone(validate('TakeContext', fixture));

export async function storage(t: TestContext, factory = new IDBFactory()) {
  const blobs = new Map<string, Blob>();
  const store = await openBrowserStore({indexedDB: factory, channel: null, locks: null,
    blobs: { async put(id, blob) { blobs.set(id, blob); }, async get(id) { return blobs.get(id)!; },
      async remove(id) { blobs.delete(id); }, async keys() { return [...blobs.keys()]; } }});
  const unused = async (): Promise<never> => { throw new Error('unused'); };
  const app = createBrowserApplication({store, identity: {id: 'test', version: '1'}, exercises: unused,
    runtime: { analyze: (_task, _progress, signal) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error('stopped')))),
      presentReport: unused, cancel() {}, dispose() {} }});
  t.after(() => { app.dispose(); store.close(); });
  return {store, app, blobs};
}
