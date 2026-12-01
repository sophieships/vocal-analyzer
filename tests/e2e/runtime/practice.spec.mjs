// A Practice take from a fake microphone, analyzed live by the application's WebAssembly core and
// in full, once saved, by the real acoustic runtime.
import { expect, test } from '../fixtures.mjs';
import { fakeMicrophone } from '../browsers.mjs';
import { SPEECH_WAV, practiceLogRow, savePracticeTake } from './studio.mjs';

test.use({ launchOptions: fakeMicrophone(SPEECH_WAV) });

test('a Practice take is saved to the practice log and is listed after a reload', async ({
  page,
}) => {
  await page.goto(process.env.E2E_ORIGIN);
  await savePracticeTake(page);
  await page.reload();
  const row = await practiceLogRow(page);
  // A take Practice saved reads like any other row (LIBRARY.md): its date and its length.
  const today = new Date().toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  await expect(row.locator('.va-row__caption')).toHaveText(new RegExp(`^${today}, 0:0\\d$`));
  await expect(row.locator('.va-row__num')).toHaveText(/^\d+ Hz$/);
  // The saved analysis makes the row open in Studio.
  await expect(row.locator('button.va-row__main')).toBeVisible();
});
