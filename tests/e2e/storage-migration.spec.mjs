// A browser that saved recordings with the version-1 store (web/app/storage/README.md) keeps
// them and its preferences when the application opens the store at its current version.
import { expect, test } from '@playwright/test';
import { SPEECH_REPORT, skipWithoutFileSystem } from './seed.mjs';

const PROVENANCE = { settings: {}, config: {}, profile: {}, runtime: { id: 'seed', version: '1' }, models: [] };

// Version-1 session rows have no audioType, which version 2 added.
const SESSIONS = [
  { id: 'legacy-1', filename: 'older-take.wav', label: null, timestamp: '2026-08-01T09:00:00.000Z', has_audio: false, result: SPEECH_REPORT },
  { id: 'legacy-2', filename: 'newer-take.wav', label: null, timestamp: '2026-08-02T09:00:00.000Z', has_audio: false, result: SPEECH_REPORT },
].map(session => ({ session, audioId: null, provenance: PROVENANCE }));

const PREFERENCES = { revision: 3, value: { schema_version: 2, display: { resonance_unit: 'vtl_cm', default_timeline_zoom: 'full' } } };

test('saved sessions and preferences of a version-1 store are listed after the application upgrades it', async ({ page }) => {
  // Creates the version-1 database before the application's first script runs, once per tab.
  await page.addInitScript(({ origin, sessions, preferences }) => {
    if (location.origin !== origin || sessionStorage.getItem('version-1-seeded')) return;
    sessionStorage.setItem('version-1-seeded', 'true');
    const opening = indexedDB.open('vocal-analyzer', 1);
    opening.onupgradeneeded = () => {
      for (const name of ['sessions', 'jobs', 'tombstones', 'preferences', 'settings', 'models', 'staging']) opening.result.createObjectStore(name);
      for (const row of sessions) opening.transaction.objectStore('sessions').put(row, row.session.id);
      opening.transaction.objectStore('preferences').put(preferences, 'current');
    };
    opening.onsuccess = () => opening.result.close();
  }, { origin: new URL(process.env.E2E_ORIGIN).origin, sessions: SESSIONS, preferences: PREFERENCES });
  await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/#analyze`);

  const rows = page.getByRole('complementary', { name: 'Recording library' }).getByRole('listitem');
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText('newer-take.wav');
  await expect(rows.nth(1)).toContainText('older-take.wav');
  await page.evaluate(() => { location.hash = '#home'; });
  // The saved resonance unit: Home reads the newest session's formant dispersion, 1166.5 Hz, as
  // 17500 / 1166.5 = 15.0 cm of vocal tract length.
  await expect(page.locator('main.va-home')).toContainText(/15\.0\s*cm/);
  expect(await page.evaluate(async () => (await indexedDB.databases()).find(({ name }) => name === 'vocal-analyzer').version)).toBeGreaterThan(1);
});
