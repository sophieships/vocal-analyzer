// Upload, report, saved session and playback with the real acoustic runtime.
import { expect, test } from '@playwright/test';
import { SPEECH_MP3, SPEECH_WAV, analyze, expectPlayback, expectSpeechMedian, libraryRows, medianPitch, recordPlayback, reportStatus } from './studio.mjs';

test('an uploaded WAV is analyzed and saved; after a reload its report opens and its recording plays', async ({ context, page }) => {
  await recordPlayback(context);
  await page.goto(process.env.E2E_ORIGIN);
  const median = await analyze(page, SPEECH_WAV);
  expectSpeechMedian(median);
  // The browser version has no transcription, and its reports carry no warning about it.
  await expect(await reportStatus(page)).toHaveText('Analysis finished.');
  // Analysis saves the session; there is no separate save step.
  await page.reload();
  await page.evaluate(() => { location.hash = '#analyze'; });
  const rows = libraryRows(page);
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('cmu-slt-a0001.wav');
  await expect(rows.first()).toContainText(`median ${median} Hz`);
  const open = rows.first().getByRole('button', { name: /^cmu-slt-a0001\.wav / });
  await open.click();
  await expect(open).toHaveAttribute('aria-pressed', 'true');
  await expect(await reportStatus(page)).toHaveText('cmu-slt-a0001.wav - loaded from history');
  expect(await medianPitch(page)).toBe(median);
  await expectPlayback(page);
});

test('an uploaded MP3 is analyzed', async ({ page }) => {
  await page.goto(process.env.E2E_ORIGIN);
  expectSpeechMedian(await analyze(page, SPEECH_MP3));
  await expect(libraryRows(page)).toHaveCount(1);
});
