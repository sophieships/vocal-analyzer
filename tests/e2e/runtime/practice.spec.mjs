// A Practice take from a fake microphone, analyzed live and in full by the real acoustic runtime.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from '../browsers.mjs';
import { agreeToRuntimeDownload, chooseGoalIfAsked } from '../releases.mjs';
import { SPEECH_WAV } from './studio.mjs';

test.use({ launchOptions: fakeMicrophone(SPEECH_WAV) });

test('a Practice take is saved to the practice log and is listed after a reload', async ({ page }) => {
  await page.goto(`${process.env.E2E_ORIGIN}/#practice`);
  await chooseGoalIfAsked(page);
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await start.click();
  await agreeToRuntimeDownload(page, 'start', page.getByRole('button', { name: 'Start', exact: true, disabled: true }).or(page.getByRole('button', { name: 'Stop', exact: true })));
  await expect(page.getByText('Listening…')).toBeVisible();
  // A take shorter than one second of audio is not kept; wait for three seconds of it.
  await expect(page.getByText(/^0:0[3-9]$/).first()).toBeVisible();
  await page.getByRole('button', { name: 'Stop' }).click();
  const recap = page.locator('[data-block="summary"]');
  await expect(recap.getByText('Take recap')).toBeVisible();
  await recap.getByRole('button', { name: 'Save and analyze' }).click();
  await expect(page.getByText('Saved — the full analysis is ready.')).toBeVisible();
  await page.reload();
  await page.evaluate(() => { location.hash = '#home'; });
  const recordings = page.locator('[data-block="recordings"]');
  await expect(recordings.getByRole('button', { name: 'Delete Free practice' })).toHaveCount(1);
  // The innermost element holding the take's name and its Delete button is its row.
  const row = recordings.locator('div').filter({ hasText: 'Free practice', has: page.getByRole('button', { name: 'Delete Free practice' }) }).last();
  await expect(row).toContainText(/Free practice\s*Practice/);
  await expect(row).toContainText(/median \d+ Hz/);
  await expect(row.getByRole('button', { name: 'Open in Studio' })).toBeVisible();
});
