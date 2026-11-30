import { ApplicationError } from '../application/contracts';
import { storageError } from './blobs';
import { jobRows, request, transaction, type StoreTransaction } from './database';
import type { BrowserStore, ModelArtifact, Staging, StoredSession } from './types';

type BlobStore = Pick<BrowserStore, 'database' | 'blobs' | 'now'>;
type GarbageStore = BlobStore & { unindexedFiles: string[] };

export async function stageBlob(
  store: BlobStore & Pick<BrowserStore, 'discardStaged'>,
  blob: Blob
): Promise<string> {
  const id = crypto.randomUUID();
  await transaction(store.database, ['staging'], 'readwrite', async (tx) => {
    await request(
      tx
        .objectStore('staging')
        .add({ state: 'writing', expiresAt: store.now() + 3_600_000 } satisfies Staging, id)
    );
  });
  try {
    await store.blobs.put(id, blob);
  } catch (error) {
    await store.discardStaged([id]);
    storageError(error);
  }
  return id;
}

export async function publishStaged(tx: StoreTransaction, ids: string[]): Promise<void> {
  const staging = tx.objectStore('staging');
  for (const id of ids) {
    const record: Staging | undefined = await request(staging.get(id));
    if (!record || record.state !== 'writing')
      throw new ApplicationError('WRITE_INTERRUPTED', 'The recording write expired. Try again.');
    await request(staging.delete(id));
  }
}

export async function discardStaged(store: BlobStore, ids: string[]): Promise<void> {
  await transaction(store.database, ['staging'], 'readwrite', async (tx) => {
    for (const id of ids)
      await request(
        tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 } satisfies Staging, id)
      );
  });
  await removeGarbage(store, ids);
}

async function removeGarbage(store: BlobStore, ids: string[]): Promise<void> {
  for (const id of ids) {
    await store.blobs.remove(id);
    await transaction(store.database, ['staging'], 'readwrite', async (tx) => {
      const staging = tx.objectStore('staging');
      const row: Staging | undefined = await request(staging.get(id));
      if (row?.state === 'garbage') await request(staging.delete(id));
    });
  }
}

/**
 * Removes only files that this database recorded an intent to delete: a garbage staging record
 * (deletion, discarded or replaced writes) or an expired writing record (an abandoned write).
 * A file with neither a row nor a staging record is kept, because it is what remains of every
 * recording when IndexedDB is lost while OPFS survives. `unindexedFiles` lists those files.
 */
export async function collectGarbage(store: GarbageStore): Promise<void> {
  const files = await store.blobs.keys();
  const { ids, unindexed } = await transaction(
    store.database,
    ['staging', 'sessions', 'jobs', 'models'],
    'readwrite',
    async (tx) => {
      const sessions: Array<StoredSession | null> = await request(
        tx.objectStore('sessions').getAll()
      );
      const jobs = await jobRows(tx.objectStore('jobs'));
      const models: ModelArtifact[] = await request(tx.objectStore('models').getAll());
      const referenced = new Set([
        ...sessions.map((row) => row?.audioId),
        ...jobs.map((row) => row.audioId),
        ...models.map((row) => row.blobId),
      ]);
      const staging = tx.objectStore('staging');
      const keys = new Set((await request(staging.getAllKeys())).map(String));
      const result: string[] = [];
      for (const key of keys) {
        const entry = (await request(staging.get(key)))!;
        if (!referenced.has(key) && (entry.state === 'garbage' || entry.expiresAt < store.now())) {
          await request(staging.put({ state: 'garbage', expiresAt: 0 } satisfies Staging, key));
          result.push(key);
        }
      }
      return {
        ids: result,
        unindexed: files.filter((file) => !referenced.has(file) && !keys.has(file)),
      };
    }
  );
  store.unindexedFiles = unindexed;
  await removeGarbage(store, ids);
}

/**
 * Deletes files the user chose from `unindexedFiles`. The inventory is taken again first, so a
 * file that gained a database row or staging record since the list was shown is kept.
 */
export async function removeUnindexedFiles(
  store: GarbageStore & Pick<BrowserStore, 'collectGarbage'>,
  ids: string[]
): Promise<void> {
  await store.collectGarbage();
  const unindexed = new Set(store.unindexedFiles);
  for (const id of ids) if (unindexed.has(id)) await store.blobs.remove(id);
  await store.collectGarbage();
}
