// Upload, report, saved session, playback and deletion with the real acoustic runtime.
import { expect, test } from '../fixtures.mjs';
import {
  SPEECH_WAV,
  analyze,
  expectPlayback,
  expectSpeechMedian,
  libraryRows,
  medianPitch,
  recordPlayback,
  recordingFiles,
  reportNotices,
} from './studio.mjs';

test('an uploaded WAV is analyzed and saved; after a reload its report opens and its recording plays, and deleting it removes the session and its recording file', async ({
  context,
  page,
}) => {
  await recordPlayback(context);
  await page.goto(process.env.E2E_ORIGIN);
  const median = await analyze(page, SPEECH_WAV);
  expectSpeechMedian(median);
  // The browser version has no transcription, and its reports carry no warning about it.
  await expect(await reportNotices(page)).toHaveCount(0);
  // Analysis saves the session; there is no separate save step.
  await page.reload();
  await page.evaluate(() => {
    location.hash = '#recordings';
  });
  const rows = libraryRows(page);
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('cmu-slt-a0001');
  await expect(rows.first()).toContainText(`${median} Hz`);
  const open = rows.first().getByRole('button', { name: /^cmu-slt-a0001 / });
  await open.click();
  await expect(open).toHaveAttribute('aria-current', 'page');
  await expect(await reportNotices(page)).toHaveCount(0);
  expect(await medianPitch(page)).toBe(median);
  await expectPlayback(page);

  expect(await recordingFiles(page)).toHaveLength(1);
  // The row's trash asks first; Cancel keeps the recording, Delete removes it at once.
  const prompt = page.getByRole('dialog', { name: 'Delete this recording?' });
  await rows.first().getByRole('button', { name: 'Delete cmu-slt-a0001' }).click();
  await expect(prompt).toContainText('Its audio and its reading are deleted.');
  await prompt.getByRole('button', { name: 'Cancel' }).click();
  await expect(prompt).toBeHidden();
  await expect(rows).toHaveCount(1);
  expect(await recordingFiles(page)).toHaveLength(1);
  await rows.first().getByRole('button', { name: 'Delete cmu-slt-a0001' }).click();
  await prompt.getByRole('button', { name: 'Delete' }).click();
  await expect(rows).toHaveCount(0);
  await expect.poll(() => recordingFiles(page)).toEqual([]);
  await page.reload();
  await page.evaluate(() => {
    location.hash = '#recordings';
  });
  // The library shows its empty state only once it has loaded the saved sessions.
  await expect(
    page.getByRole('region', { name: 'Recordings' }).getByText('No recordings yet')
  ).toBeVisible();
  await expect(rows).toHaveCount(0);
  expect(await recordingFiles(page)).toEqual([]);
});
