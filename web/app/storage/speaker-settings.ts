import { ApplicationError } from '../application/contracts';
import { request } from './database';
import { EMBEDDINGS_KEY, hasEmbeddingSession } from './import-merge';
import { tombstoneKey } from './types';

/**
 * The value `updateSetting` stores for `key`, inside its transaction. Speaker embeddings of deleted
 * sessions are dropped, and each speaker reference the update removes gets a tombstone; every other
 * setting is stored as given.
 */
export async function speakerSettingToStore(
  tx: IDBTransaction,
  key: string,
  previous: unknown,
  value: unknown,
  now: () => number
): Promise<unknown> {
  if (key === EMBEDDINGS_KEY) {
    if (!Array.isArray(value))
      throw new ApplicationError('SETTING_INVALID', 'Speaker embeddings must be an array.');
    const retained = [];
    for (const row of value as unknown[]) {
      if (!hasEmbeddingSession(row)) {
        throw new ApplicationError(
          'SETTING_INVALID',
          'Speaker embedding requires a session identity.'
        );
      }
      if (!(await request(tx.objectStore('tombstones').get(row.session_id)))) retained.push(row);
    }
    return retained;
  }
  if (key === 'speaker-references') {
    if ((previous !== undefined && !Array.isArray(previous)) || !Array.isArray(value))
      throw new ApplicationError('SETTING_INVALID', 'Speaker references must be an array.');
    type Reference = Parameters<typeof tombstoneKey.speakerReference>[0];
    const kept = new Set(
      value.map((row: Reference) => JSON.stringify(tombstoneKey.speakerReference(row)))
    );
    for (const row of (previous ?? []) as Reference[]) {
      const deleted = tombstoneKey.speakerReference(row);
      if (!kept.has(JSON.stringify(deleted)))
        await request(tx.objectStore('tombstones').put({ deletedAt: now() }, deleted));
    }
  }
  return value;
}
