// A backup exported from one browser profile restores the analyzed session in another.
import { expect, test } from '@playwright/test';
import { agreeToRuntimeDownload } from '../releases.mjs';
import { SPEECH_WAV, analyze, expectPlayback, expectSpeechMedian, libraryRows, medianPitch, openSettings, recordPlayback, reportStatus } from './studio.mjs';

test('a backup restores the saved session, its report and its recording in a new browser profile', async ({ browser, page }) => {
  await page.goto(process.env.E2E_ORIGIN);
  const median = await analyze(page, SPEECH_WAV);
  expectSpeechMedian(median);
  await openSettings(page);
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  const download = await downloaded;
  expect(download.suggestedFilename()).toMatch(/^vocal-analyzer-backup-\d{4}-\d{2}-\d{2}\.vab$/);
  const backup = test.info().outputPath(download.suggestedFilename());
  await download.saveAs(backup);
  await expect(page.getByText(/^Backup downloaded \(/)).toBeVisible();

  const restored = await browser.newContext();
  try {
    await recordPlayback(restored);
    const other = await restored.newPage();
    await other.goto(`${process.env.E2E_ORIGIN}/#settings`);
    // The file is chosen as soon as Settings shows, which can be before the application's
    // storage is open; the import waits for it.
    await other.getByLabel('Backup file').setInputFiles(backup);
    await expect(other.getByText(/^Imported 1 recording\./)).toBeVisible();
    await other.evaluate(() => { location.hash = '#analyze'; });
    const rows = libraryRows(other);
    await expect(rows).toHaveCount(1);
    await rows.first().getByRole('button', { name: /^cmu-slt-a0001\.wav / }).click();
    // The new profile has no runtime, and showing the report needs it.
    await agreeToRuntimeDownload(other, 'open', other.locator('#status-text').filter({ hasText: 'loaded from history' }));
    await expect(await reportStatus(other)).toHaveText('cmu-slt-a0001.wav - loaded from history');
    expect(await medianPitch(other)).toBe(median);
    await expectPlayback(other);
  } finally {
    await restored.close();
  }
});
