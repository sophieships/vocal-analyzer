/*
 * The person's preferences in the browser store: one snapshot, `{revision, value}`, under the key
 * `current` of the `preferences` store. A patch is applied only against the revision its caller
 * read, so an edit based on preferences another tab has since changed is refused.
 */
import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { request, transaction, type StoreTransaction } from './database';
import { validateJson } from './archive-format';
import {
  applyPreferencesPatch,
  validatePreferences,
  validatePreferencesPatch,
} from './preferences';
import type { BrowserStore, PreferencesSnapshot } from './types';

const defaults = (): PreferencesSnapshot => ({ revision: 0, value: { schema_version: 2 } });

export async function getPreferences(store: BrowserStore): Promise<PreferencesSnapshot> {
  const snapshot = (await store.read<PreferencesSnapshot>('preferences', 'current')) ?? defaults();
  return { ...snapshot, value: validatePreferences(snapshot.value) };
}

/** Keep the recording selected when re-analysis replaces its session, or remove all its links. */
export async function replaceRecordingReferences(
  tx: StoreTransaction,
  id: string,
  replacement: string | null
): Promise<void> {
  const prefs = tx.objectStore('preferences');
  const current = await request(prefs.get('current'));
  if (!current?.value.reference_recordings) return;
  const references = current.value.reference_recordings;
  const changes = Object.keys(references).filter((goal) => references[goal] === id);
  if (!changes.length) return;
  const value = applyPreferencesPatch(current.value, {
    reference_recordings: Object.fromEntries(changes.map((goal) => [goal, replacement])),
  });
  await request(prefs.put({ revision: current.revision + 1, value }, 'current'));
}

export async function patchPreferences(
  store: BrowserStore,
  patch: Contracts['PreferencesPatch'],
  expectedRevision: number
): Promise<PreferencesSnapshot> {
  validatePreferencesPatch(patch);
  validateJson(patch);
  const result = await transaction(
    store.database,
    ['preferences', 'sessions'],
    'readwrite',
    async (tx) => {
      const prefs = tx.objectStore('preferences');
      const snapshot: PreferencesSnapshot = (await request(prefs.get('current'))) ?? defaults();
      if (snapshot.revision !== expectedRevision)
        throw new ApplicationError(
          'PREFERENCES_CONFLICT',
          'Preferences changed in another tab. Reload them before saving.',
          409,
          { revision: snapshot.revision }
        );
      for (const id of Object.values(patch.reference_recordings ?? {})) {
        if (id !== null && !(await request(tx.objectStore('sessions').get(id))))
          throw new ApplicationError(
            'PREFERENCES_INVALID',
            'Choose a saved recording as the reference.'
          );
      }
      const value = validatePreferences(applyPreferencesPatch(snapshot.value, patch));
      const next = { revision: snapshot.revision + 1, value };
      await request(prefs.put(next, 'current'));
      return next;
    }
  );
  store.changed({ kind: 'preferences' });
  return result;
}
