// Settings fills the "Storage use" row once it has read the store. That row sits above the
// Backup row, so the Backup buttons have to be where they are before it fills in, or a tap
// aimed at "Export backup" lands on something else.
import { expect, test } from '@playwright/test';
import { skipWithoutFileSystem } from './seed.mjs';

const USAGE = /^(Using .+|This browser does not report how much storage Vocal Analyzer uses\.)$/;

// Holds every storage estimate until the page calls `releaseStorageEstimate()`.
const holdStorageEstimate = () => {
  const estimate = StorageManager.prototype.estimate;
  const released = new Promise(resolve => { window.releaseStorageEstimate = resolve; });
  StorageManager.prototype.estimate = async function () {
    await released;
    return estimate.call(this);
  };
};

// The Export button's top edge, from the top of the document.
const exportTop = page => page.getByRole('button', { name: 'Export backup' })
  .evaluate(button => button.getBoundingClientRect().top + window.scrollY);

for (const viewport of [{ width: 1280, height: 720 }, { width: 390, height: 844 }]) {
  test(`the Backup buttons stay in place when the storage use fills in (${viewport.width} px wide)`, async ({ page }) => {
    await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/docs/`);
    await page.setViewportSize(viewport);
    // Sections rise 10 px as they appear; without that motion, only the storage row can move
    // the buttons.
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.addInitScript(holdStorageEstimate);
    await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
    await expect(page.getByText('Checking storage use…')).toBeVisible();
    const exportButton = page.getByRole('button', { name: 'Export backup' });
    await exportButton.evaluate(button => button.scrollIntoView({ block: 'center', behavior: 'instant' }));
    const before = await exportTop(page);
    const aim = await exportButton.boundingBox();

    await page.evaluate(() => window.releaseStorageEstimate());
    // The usage text, the persistence sentence and the persistence button are set together.
    await expect(page.getByText(USAGE)).toBeVisible();
    expect(await exportTop(page)).toBe(before);

    // A tap aimed at the button before the row filled in still exports.
    const downloaded = page.waitForEvent('download');
    await page.mouse.click(aim.x + aim.width / 2, aim.y + aim.height / 2);
    expect((await downloaded).suggestedFilename()).toMatch(/^vocal-analyzer-backup-.+\.vab$/);
  });
}

test('Export backup clicked as soon as Settings opens downloads a backup', async ({ page }) => {
  await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/docs/`);
  // Without smooth scrolling or the sections' entrance rise, the click's scroll into view
  // ends before the click lands.
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  expect((await downloaded).suggestedFilename()).toMatch(/^vocal-analyzer-backup-.+\.vab$/);
});
