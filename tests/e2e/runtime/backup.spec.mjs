// A backup exported from one browser profile restores its recordings, reports, settings and
// practice log in another.
import { expect, skipFirstRun, test } from '../fixtures.mjs';
import { fakeMicrophone } from '../browsers.mjs';
import { agreeToRuntimeDownload } from '../releases.mjs';
import { confirmRestore } from '../seed.mjs';
import {
  SPEECH_WAV,
  analyze,
  expectPlayback,
  expectSpeechMedian,
  libraryRows,
  medianPitch,
  openSettings,
  practiceLogRow,
  recordPlayback,
  reportNotices,
  savePracticeTake,
} from './studio.mjs';

test.use({ launchOptions: fakeMicrophone(SPEECH_WAV) });

test('a backup restores saved sessions, their reports and recordings, the settings and the practice log in a new browser profile', async ({
  browser,
  page,
}) => {
  await page.goto(process.env.E2E_ORIGIN);
  const median = await analyze(page, SPEECH_WAV);
  expectSpeechMedian(median);
  await savePracticeTake(page);
  await openSettings(page);
  const unitRow = page.locator('.va-setting', { hasText: 'Resonance unit' });
  await unitRow
    .getByRole('group', { name: 'Resonance unit' })
    .getByRole('button', { name: 'cm' })
    .click();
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
    // storage is open; the restore waits for it.
    await other.getByLabel('Backup file').setInputFiles(backup);
    await confirmRestore(other);
    await expect(other.getByText(/^Restored 2 recordings and 1 practice record\./)).toBeVisible();
    await other.reload();

    const take = await practiceLogRow(other);
    // The take's date, its time of day because the analyzed recording shares the day, and its length.
    const today = new Date().toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
    await expect(take.locator('.va-row__caption')).toHaveText(
      new RegExp(`^${today}, \\d+:\\d\\d [ap]m, 0:0\\d$`)
    );
    await expect(take.locator('.va-row__num')).toHaveText(/^\d+ Hz$/);

    await other.evaluate(() => {
      location.hash = '#recordings';
    });
    const rows = libraryRows(other);
    await expect(rows).toHaveCount(2);
    await rows
      .filter({ hasText: 'cmu-slt-a0001' })
      .getByRole('button', { name: /^cmu-slt-a0001 / })
      .click();
    // The new profile has no runtime, and showing the report needs it.
    await agreeToRuntimeDownload(
      other,
      other.locator('#studio-top .va-reading__title').filter({ hasText: 'cmu-slt-a0001' })
    );
    await expect(await reportNotices(other)).toHaveCount(0);
    expect(await medianPitch(other)).toBe(median);
    // The restored resonance unit: the report reads resonance as vocal tract length.
    await expect(
      other.locator('#studio-top .va-band-scale[data-metric="resonance"] .bs-value')
    ).toHaveText(/^\d+\.\d cm$/);
    await expectPlayback(other);
  } finally {
    await restored.close();
  }
});
