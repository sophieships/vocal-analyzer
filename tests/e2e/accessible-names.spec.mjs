// Accessible names as the browser computes them, which jsdom does not. Runs against the
// assembled browser release (see README.md). Settings shows its controls only once it has read
// the saved settings, which needs the origin private file system.
import { expect, test } from './fixtures.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN });

test('the Settings resonance-unit control is named', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.goto('/#settings');
  await expect(page.getByRole('group', { name: 'Resonance unit' })).toBeVisible();
});
