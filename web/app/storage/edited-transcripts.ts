/*
 * A session's edited transcript in the browser store: the `editedTranscript` field of its
 * `sessions` row, in the shape the installed app keeps in its sidecar (models/edited_transcript.py).
 */
import { validate } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { request, transaction } from './database';
import { validateJson } from './archive-format';
import { missing } from './types';
import type { BrowserStore, StoredSession } from './types';

/** Replaces session `id`'s edited transcript with `edited`; NOT_FOUND when the session is gone. */
export async function putEditedTranscript(store: BrowserStore, id: string, edited: Contracts['EditedTranscript']): Promise<void> {
  edited = structuredClone(validate('EditedTranscript', edited));
  validateJson(edited);
  await transaction(store.database, ['sessions'], 'readwrite', async tx => {
    const sessions = tx.objectStore('sessions');
    const row: StoredSession = await request(sessions.get(id)) ?? missing('Session', id);
    await request(sessions.put({ ...row, editedTranscript: edited } satisfies StoredSession, id));
  });
  store.changed({ kind: 'sessions', id });
}
