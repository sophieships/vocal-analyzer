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
  await page.evaluate(() => { location.hash = '#studio'; });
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
  // A delete from the row's ⋯ sheet hides the row behind an 8 s undo bar; Undo brings it back.
  const undoBar = page.getByRole('status').filter({ hasText: 'Deleted cmu-slt-a0001.wav' });
  const deleteRow = async () => {
    await rows.first().getByRole('button', { name: 'More actions for cmu-slt-a0001.wav' }).click();
    await page.getByRole('dialog', { name: 'cmu-slt-a0001.wav' }).getByRole('button', { name: 'Delete recording' }).click();
  };
  await deleteRow();
  await expect(rows).toHaveCount(0);
  await undoBar.getByRole('button', { name: 'Undo' }).click();
  await expect(rows).toHaveCount(1);
  expect(await recordingFiles(page)).toHaveLength(1);
  await deleteRow();
  await expect(rows).toHaveCount(0);
  // The delete is sent when the bar closes; the pointer leaves the bar first, since hover holds it.
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  await expect(undoBar).toBeHidden({ timeout: 15_000 });
  await expect.poll(() => recordingFiles(page)).toEqual([]);
  await page.reload();
  await page.evaluate(() => { location.hash = '#studio'; });
  // The library shows its empty state only once it has loaded the saved sessions.
  await expect(page.getByRole('complementary', { name: 'Recording library' }).getByText('No recordings yet — drop an audio file to analyze one.')).toBeVisible();
  await expect(rows).toHaveCount(0);
  expect(await recordingFiles(page)).toEqual([]);
});
