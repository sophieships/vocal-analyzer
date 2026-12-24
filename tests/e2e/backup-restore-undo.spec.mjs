// Restore and its undo in the browser version's Settings (SETTINGS.md, "Confirm sheet, then
// undo"). The first backup sets a goal and a pitch band of 170 to 230 Hz; the second adds a
// recording and carries 160 to 220 Hz. The sheet names both before anything is written, the
// restore replaces the band, and Undo removes the recording and puts 170 to 230 Hz back.
// jsdom covers the sheet's and statuses' wording (tests/test_web/test_settings_device_static.py)
// and the store covers the journal (tests/test_web/browser-restore-undo.test.ts); this covers the real
// storage behind the page.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test } from './fixtures.mjs';
import { backupFile, confirmRestore, SPEECH_REPORT, skipWithoutFileSystem } from './seed.mjs';

// A backup carries the whole config; the reader refuses a partial one.
const { config } = JSON.parse(
  readFileSync(resolve(import.meta.dirname, '../../web/app/application/catalog.json'), 'utf8')
);
const GOAL = {
  key: 'app-config',
  value: {
    ...config,
    goal_profile: 'feminine_reference',
    goal_profile_chosen: true,
    analysis_settings: { ...config.analysis_settings, goal_profile: 'feminine_reference' },
  },
};
const band = (low, high) => ({ target_overrides: { pitch: { low, high } } });
const take = {
  id: 'take-1',
  filename: 'take-1.wav',
  label: null,
  timestamp: '2026-10-01T10:00:00Z',
  has_audio: true,
  result: SPEECH_REPORT,
};

const bandField = (page, edge) =>
  page.getByRole('spinbutton', { name: `Pitch band, ${edge} edge` });

test('a restore names what it adds and replaces, writes it, and Undo takes it back', async ({
  page,
}) => {
  await skipWithoutFileSystem(page, process.env.E2E_ORIGIN);
  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  await page.getByLabel('Backup file').setInputFiles({
    ...backupFile([], { settings: [GOAL], preferences: band(170, 230) }),
    name: 'local.vab',
  });
  await confirmRestore(page);
  await expect(
    page.getByText(
      'Restored the backup; it added nothing new. Replaced your bands and your profile.'
    )
  ).toBeVisible();
  await expect(bandField(page, 'low')).toHaveValue('170');
  await expect(bandField(page, 'high')).toHaveValue('230');

  await page.getByLabel('Backup file').setInputFiles({
    ...backupFile([take], { audio: true, settings: [GOAL], preferences: band(160, 220) }),
    name: 'old-phone.vab',
  });
  const sheet = page.getByRole('dialog', { name: 'Restore this backup?' });
  await expect(sheet).toContainText(
    "Adds 1 recording. Replaces your bands with the backup's. Undo takes it back right after."
  );
  await expect(bandField(page, 'low')).toHaveValue('170');
  await confirmRestore(page);
  await expect(page.getByText('Restored 1 recording. Replaced your bands.')).toBeVisible();
  await expect(bandField(page, 'low')).toHaveValue('160');
  await expect(bandField(page, 'high')).toHaveValue('220');

  const bar = page.locator('.va-undo');
  await expect(bar).toContainText('Restored old-phone.vab');
  await bar.getByRole('button', { name: 'Undo' }).click();
  await expect(
    page.getByText('Undid the restore. Removed 1 recording. Put back your bands.')
  ).toBeVisible();
  await expect(bandField(page, 'low')).toHaveValue('170');
  await expect(bandField(page, 'high')).toHaveValue('230');
  await page.reload();
  await expect(bandField(page, 'low')).toHaveValue('170');
  await page.evaluate(() => {
    location.hash = '#recordings';
  });
  await expect(page.getByText('take-1.wav')).toHaveCount(0);
});
