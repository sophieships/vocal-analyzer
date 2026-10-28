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
  await expect(row.locator('.va-row__caption')).toHaveText(/^Practice: today, \d+:\d\d/);
  await expect(row.locator('.va-row__num')).toHaveText(/^\d+ Hz$/);
  // The saved analysis makes the row open in Studio.
  await expect(row.locator('button.va-row__main')).toBeVisible();
});
