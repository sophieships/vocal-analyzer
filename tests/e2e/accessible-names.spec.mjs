// Accessible names as the browser computes them, which jsdom does not. Runs against the
// assembled browser release (see README.md). Settings shows its controls only once it has read
// the saved settings, which needs the origin private file system.
import { expect, test } from '@playwright/test';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN });

test('the Settings gender-coding switch is named', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.goto('/#settings');
  await expect(page.getByRole('switch', { name: 'Gender coding' })).toBeVisible();
});
