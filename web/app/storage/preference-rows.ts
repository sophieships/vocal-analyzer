/*
 * The person's preferences in the browser store: one snapshot, `{revision, value}`, under the key
 * `current` of the `preferences` store. A patch is applied only against the revision its caller
 * read, so an edit based on preferences another tab has since changed is refused.
 */
import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { request, transaction } from './database';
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

export async function patchPreferences(
  store: BrowserStore,
  patch: Contracts['PreferencesPatch'],
  expectedRevision: number
): Promise<PreferencesSnapshot> {
  validatePreferencesPatch(patch);
  validateJson(patch);
  const result = await transaction(store.database, ['preferences'], 'readwrite', async (tx) => {
    const prefs = tx.objectStore('preferences');
    const snapshot: PreferencesSnapshot = (await request(prefs.get('current'))) ?? defaults();
    if (snapshot.revision !== expectedRevision)
      throw new ApplicationError(
        'PREFERENCES_CONFLICT',
        'Preferences changed in another tab. Reload them before saving.',
        409,
        { revision: snapshot.revision }
      );
    const value = validatePreferences(applyPreferencesPatch(snapshot.value, patch));
    const next = { revision: snapshot.revision + 1, value };
    await request(prefs.put(next, 'current'));
    return next;
  });
  store.changed({ kind: 'preferences' });
  return result;
}
