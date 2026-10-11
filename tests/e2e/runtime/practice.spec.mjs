// A Practice take from a fake microphone, analyzed live and in full by the real acoustic runtime.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from '../browsers.mjs';
import { SPEECH_WAV, practiceLogRow, savePracticeTake } from './studio.mjs';

test.use({ launchOptions: fakeMicrophone(SPEECH_WAV) });

test('a Practice take is saved to the practice log and is listed after a reload', async ({ page }) => {
  await page.goto(process.env.E2E_ORIGIN);
  await savePracticeTake(page);
  await page.reload();
  const row = await practiceLogRow(page);
  await expect(row).toContainText(/Free practice\s*Practice/);
  await expect(row).toContainText(/median \d+ Hz/);
  await expect(row.getByRole('button', { name: 'Open in Studio' })).toBeVisible();
});
