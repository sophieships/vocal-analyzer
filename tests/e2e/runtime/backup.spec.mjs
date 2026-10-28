// A backup exported from one browser profile restores its recordings, reports, settings and
// practice log in another.
import { expect, skipFirstRun, test } from '../fixtures.mjs';
import { fakeMicrophone } from '../browsers.mjs';
import { agreeToRuntimeDownload } from '../releases.mjs';
import { SPEECH_WAV, analyze, expectPlayback, expectSpeechMedian, libraryRows, medianPitch, openSettings, practiceLogRow, recordPlayback, reportStatus, savePracticeTake } from './studio.mjs';

test.use({ launchOptions: fakeMicrophone(SPEECH_WAV) });

test('a backup restores saved sessions, their reports and recordings, the settings and the practice log in a new browser profile', async ({ browser, page }) => {
  await page.goto(process.env.E2E_ORIGIN);
  const median = await analyze(page, SPEECH_WAV);
  expectSpeechMedian(median);
  await savePracticeTake(page);
  await openSettings(page);
  const unitRow = page.locator('.va-setting', { hasText: 'Resonance unit' });
  await unitRow.getByRole('group', { name: 'Resonance unit' }).getByRole('button', { name: 'cm' }).click();
  await expect(unitRow.getByRole('status')).toHaveText('Saved');
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  const download = await downloaded;
  expect(download.suggestedFilename()).toMatch(/^vocal-analyzer-backup-\d{4}-\d{2}-\d{2}\.vab$/);
  const backup = test.info().outputPath(download.suggestedFilename());
  await download.saveAs(backup);
  await expect(page.getByText(/^Backup downloaded \(/)).toBeVisible();

  const restored = await browser.newContext();
  await restored.addInitScript(skipFirstRun);
  try {
    await recordPlayback(restored);
    const other = await restored.newPage();
    await other.goto(`${process.env.E2E_ORIGIN}/#settings`);
    // The file is chosen as soon as Settings shows, which can be before the application's
    // storage is open; the import waits for it.
    await other.getByLabel('Backup file').setInputFiles(backup);
    await expect(other.getByText(/^Imported 2 recordings\./)).toBeVisible();
    await other.reload();

    const take = await practiceLogRow(other);
    await expect(take.locator('.va-row__caption')).toHaveText(/^Practice: today, \d+:\d\d/);
    await expect(take.locator('.va-row__num')).toHaveText(/^\d+ Hz$/);

    await other.evaluate(() => { location.hash = '#studio'; });
    const rows = libraryRows(other);
    await expect(rows).toHaveCount(2);
    await rows.filter({ hasText: 'cmu-slt-a0001.wav' }).getByRole('button', { name: /^cmu-slt-a0001\.wav / }).click();
    // The new profile has no runtime, and showing the report needs it.
    await agreeToRuntimeDownload(other, 'open', other.locator('#status-text').filter({ hasText: 'loaded from history' }));
    await expect(await reportStatus(other)).toHaveText('cmu-slt-a0001.wav - loaded from history');
    expect(await medianPitch(other)).toBe(median);
    // The restored resonance unit: the report reads resonance as vocal tract length.
    await expect(other.locator('#studio-top .va-band-scale[data-metric="resonance"] .bs-value')).toHaveText(/^\d+\.\d cm$/);
    await expectPlayback(other);
  } finally {
    await restored.close();
  }
});
