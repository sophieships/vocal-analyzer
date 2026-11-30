/*
 * Settings in the browser store: one JSON value per key in the `settings` store. Speaker
 * settings go through speaker-settings.ts, which keeps their tombstones in step.
 */
import { ApplicationError } from '../application/contracts';
import { request, transaction } from './database';
import { validateJson } from './archive-format';
import { speakerSettingToStore } from './speaker-settings';
import type { BrowserStore } from './types';

export async function putSetting(store: BrowserStore, key: string, value: unknown): Promise<void> {
  validateJson(value);
  if (!key || key.length > 200)
    throw new ApplicationError('SETTING_INVALID', 'Setting key must contain 1–200 characters.');
  await transaction(store.database, ['settings'], 'readwrite', async (tx) => {
    await request(tx.objectStore('settings').put(value, key));
  });
  store.changed({ kind: 'settings', id: key });
}

export async function updateSetting<T>(
  store: BrowserStore,
  key: string,
  update: (value: T | undefined) => T
): Promise<void> {
  if (!key || key.length > 200)
    throw new ApplicationError('SETTING_INVALID', 'Setting key must contain 1–200 characters.');
  await transaction(store.database, ['settings', 'tombstones'], 'readwrite', async (tx) => {
    const settings = tx.objectStore('settings');
    const previous: unknown = await request(settings.get(key));
    const value: unknown = update(structuredClone(previous) as T | undefined);
    validateJson(value);
    await request(
      settings.put(await speakerSettingToStore(tx, key, previous, value, store.now), key)
    );
  });
  store.changed({ kind: 'settings', id: key });
}
