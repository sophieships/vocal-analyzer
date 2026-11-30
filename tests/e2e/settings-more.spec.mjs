// More settings: on a phone each section opens in place from its Summary row, which is at least
// 44 px tall and becomes the section's plain heading; on a desktop an index beside the sections
// brings each one into view. Settings shows its sections only once it has read the saved
// settings, which needs the origin private file system.
import { expect, test } from './fixtures.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test('at 390 px a Summary row opens its section in place and closes it again', async ({ page }) => {
  await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/`);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  const row = page.getByRole('button', { name: /^Analysis defaults/ });
  await expect(row).toHaveAttribute('aria-expanded', 'false');
  await expect(row).toContainText('Standard for new recordings.');
  expect((await row.boundingBox()).height).toBeGreaterThanOrEqual(44);
  const formantMode = page.getByLabel('Formant mode');
  await expect(formantMode).toBeHidden();

  await row.click();
  await expect(row).toHaveAttribute('aria-expanded', 'true');
  await expect(formantMode).toBeVisible();
  // Opened, the row is a plain heading: no card edge around it, and no summary sentence.
  await expect(row).toHaveCSS('border-top-color', 'rgba(0, 0, 0, 0)');
  await expect(row.getByText('Standard for new recordings.')).toBeHidden();
  expect((await formantMode.boundingBox()).height).toBeGreaterThanOrEqual(42);

  await row.click();
  await expect(formantMode).toBeHidden();
  await expect(page.getByRole('link', { name: /^Help/ })).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Settings sections' })).toBeHidden();
});

test('at desktop width the index brings a section into view', async ({ page }) => {
  await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/`);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  const index = page.getByRole('navigation', { name: 'Settings sections' });
  await expect(index.getByRole('button')).toHaveText([
    'Profile and bands',
    'Display',
    'Analysis defaults',
    'Storage and backup',
    'Analyzer',
    'Layout and setup',
  ]);
  for (const entry of await index.getByRole('button').all()) {
    expect((await entry.boundingBox()).height).toBeGreaterThanOrEqual(44);
  }
  await index.getByRole('button', { name: 'Layout and setup' }).click();
  await expect(page.getByRole('heading', { name: 'Layout and setup' })).toBeInViewport();
  await expect(index.getByRole('button', { name: 'Layout and setup' })).toHaveAttribute(
    'aria-current',
    'true'
  );
  await expect(page.getByRole('button', { name: 'Reset to the standard gauges' })).toBeVisible();
});
