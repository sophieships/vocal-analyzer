// Upload, report, saved session, playback and deletion with the real acoustic runtime.
import { expect, test } from '@playwright/test';
import { SPEECH_WAV, analyze, expectPlayback, expectSpeechMedian, libraryRows, medianPitch, recordPlayback, recordingFiles, reportStatus } from './studio.mjs';

test('an uploaded WAV is analyzed and saved; after a reload its report opens and its recording plays, and deleting it removes the session and its recording file', async ({ context, page }) => {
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

  expect(await recordingFiles(page)).toHaveLength(1);
  page.once('dialog', dialog => dialog.accept());
  await rows.first().getByRole('button', { name: 'Delete cmu-slt-a0001.wav' }).click();
  await expect(rows).toHaveCount(0);
  await page.reload();
  await page.evaluate(() => { location.hash = '#analyze'; });
  // The library shows its empty state only once it has loaded the saved sessions.
  await expect(page.getByRole('complementary', { name: 'Recording library' }).getByText('No recordings yet — drop an audio file to analyze one.')).toBeVisible();
  await expect(rows).toHaveCount(0);
  expect(await recordingFiles(page)).toEqual([]);
});
