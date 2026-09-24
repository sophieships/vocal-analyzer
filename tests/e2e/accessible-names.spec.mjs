// Accessible names as the browser computes them, which jsdom does not. Runs against the
// assembled browser release (see README.md).
import { expect, test } from '@playwright/test';

test.use({ baseURL: process.env.E2E_ORIGIN });

test('the Settings gender-coding switch is named', async ({ page }) => {
  await page.goto('/#settings');
  await expect(page.getByRole('switch', { name: 'Gender coding' })).toBeVisible();
});
