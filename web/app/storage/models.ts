/*
 * Model artifacts in the browser store: a `models` row per model id, its bytes in an OPFS blob that
 * replaced or deleted models hand to garbage collection.
 */
import { ApplicationError } from '../application/contracts';
import { sha256 } from './blobs';
import { request, transaction } from './database';
import { missing } from './types';
import type { BrowserStore, ModelArtifact, Staging } from './types';

export async function putModel(
  store: BrowserStore,
  model: Omit<ModelArtifact, 'blobId' | 'byteLength' | 'mediaType'>,
  blob: Blob
): Promise<ModelArtifact> {
  if ((await sha256(blob)) !== model.sha256)
    throw new ApplicationError(
      'MODEL_CHECKSUM',
      'Downloaded model checksum does not match its manifest.'
    );
  const blobId = await store.stageBlob(blob);
  const entry = { ...model, blobId, byteLength: blob.size, mediaType: blob.type };
  try {
    await transaction(store.database, ['models', 'staging'], 'readwrite', async (tx) => {
      const models = tx.objectStore('models');
      const previous: ModelArtifact | undefined = await request(models.get(model.id));
      await store.publishStaged(tx, [blobId]);
      await request(models.put(entry, model.id));
      if (previous)
        await request(
          tx
            .objectStore('staging')
            .put({ state: 'garbage', expiresAt: 0 } satisfies Staging, previous.blobId)
        );
    });
  } catch (error) {
    await store.discardStaged([blobId]);
    throw error;
  }
  store.changed({ kind: 'models', id: model.id });
  return entry;
}

export async function getModel(
  store: BrowserStore,
  id: string
): Promise<{ metadata: ModelArtifact; blob: Blob }> {
  const metadata = (await store.read<ModelArtifact>('models', id)) ?? missing('Model', id);
  return {
    metadata,
    blob: new Blob([await store.blobs.get(metadata.blobId)], { type: metadata.mediaType }),
  };
}

export async function deleteModel(store: BrowserStore, id: string): Promise<void> {
  await transaction(store.database, ['models', 'staging'], 'readwrite', async (tx) => {
    const models = tx.objectStore('models');
    const row: ModelArtifact | undefined = await request(models.get(id));
    if (!row) return;
    await request(models.delete(id));
    await request(
      tx
        .objectStore('staging')
        .put({ state: 'garbage', expiresAt: 0 } satisfies Staging, row.blobId)
    );
  });
  store.changed({ kind: 'models', id });
  await store.collectGarbage();
}
