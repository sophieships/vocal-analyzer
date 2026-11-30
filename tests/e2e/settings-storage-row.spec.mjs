// Settings fills the "Storage use" row once it has read the store. That row sits above the
// Backup row, so the Backup buttons have to be where they are before it fills in, or a tap
// aimed at "Export backup" lands on something else.
import { expect, test } from './fixtures.mjs';
import { openSettingsSection, skipWithoutFileSystem } from './seed.mjs';

const USAGE = /^(Using .+|This browser does not report how much storage Vocal Analyzer uses\.)$/;

// Holds every storage estimate until the page calls `releaseStorageEstimate()`.
const holdStorageEstimate = () => {
  const estimate = StorageManager.prototype.estimate;
  const released = new Promise((resolve) => {
    window.releaseStorageEstimate = resolve;
  });
  StorageManager.prototype.estimate = async function () {
    await released;
    return estimate.call(this);
  };
};

// The Export button's top edge, from the top of the document.
const exportTop = (page) =>
  page
    .getByRole('button', { name: 'Export backup' })
    .evaluate((button) => button.getBoundingClientRect().top + window.scrollY);

for (const viewport of [
  { width: 1280, height: 720 },
  { width: 390, height: 844 },
]) {
  test(`the Backup buttons stay in place when the storage use fills in (${viewport.width} px wide)`, async ({
    page,
  }) => {
    await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/docs/`);
    await page.setViewportSize(viewport);
    await page.addInitScript(holdStorageEstimate);
    await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
    await openSettingsSection(page, 'Storage and backup');
    // The storage row's own line, not the Summary row's sentence.
    await expect(page.locator('p', { hasText: /^Checking storage use…$/ })).toBeVisible();
    const exportButton = page.getByRole('button', { name: 'Export backup' });
    await exportButton.evaluate((button) =>
      button.scrollIntoView({ block: 'center', behavior: 'instant' })
    );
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
  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  expect((await downloaded).suggestedFilename()).toMatch(/^vocal-analyzer-backup-.+\.vab$/);
});

// The targets, the storage row and the packages fill in as Settings loads. Settings is shown once
// they have, so a control further down is already where it stays when it can first be pressed.
test('Settings shows the practice reminder button where it stays once Settings has loaded', async ({
  page,
}) => {
  await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/docs/`);
  await page.addInitScript(() => {
    window.reminderTops = [];
    const sample = () => {
      const button = [...document.querySelectorAll('button')].find(
        (item) => item.textContent === 'Add a practice reminder'
      );
      if (button?.checkVisibility()) {
        const top = button.getBoundingClientRect().top + window.scrollY;
        if (window.reminderTops.at(-1) !== top) window.reminderTops.push(top);
      }
      requestAnimationFrame(sample);
    };
    requestAnimationFrame(sample);
  });
  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  await expect(page.getByText('Pick a profile above to set your bands.')).toBeVisible();
  await expect(page.getByText(USAGE)).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Source code and licenses' })).toBeVisible();
  expect(await page.evaluate(() => window.reminderTops)).toHaveLength(1);
});

// The names of the files in the recording store's directory of the origin private file system.
const storedFiles = (page) =>
  page.evaluate(async () => {
    const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle(
      'vocal-analyzer',
      { create: true }
    );
    const names = [];
    for await (const handle of directory.values())
      if (handle.kind === 'file') names.push(handle.name);
    return names.sort();
  });

test('files without a database entry come back on Undo, are deleted when the undo bar closes, and stay gone after a reload', async ({
  page,
}) => {
  await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/docs/`);
  // The help pages do not open the store, so two files can be written beside it with no row or staging record.
  await page.evaluate(async () => {
    const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle(
      'vocal-analyzer',
      { create: true }
    );
    for (const name of ['stray-1', 'stray-2']) {
      const writable = await (
        await directory.getFileHandle(name, { create: true })
      ).createWritable();
      await writable.write(new Uint8Array([1, 2, 3, 4]));
      await writable.close();
    }
  });
  expect(await storedFiles(page)).toEqual(['stray-1', 'stray-2']);

  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  await openSettingsSection(page, 'Storage and backup');
  const row = page.locator('.va-setting', {
    has: page.getByText('Files without a database entry', { exact: true }),
  });
  await expect(row).toBeVisible();
  await expect(
    row.getByText(/^2 stored files have no entry in the browser database\./)
  ).toBeVisible();

  const bar = page.locator('.va-undo');
  await row.getByRole('button', { name: 'Delete files' }).click();
  await expect(row).toBeHidden();
  await expect(bar).toContainText('Deleted 2 stray files');
  await bar.getByRole('button', { name: 'Undo' }).click();
  await expect(row).toBeVisible();
  expect(await storedFiles(page)).toEqual(['stray-1', 'stray-2']);

  await row.getByRole('button', { name: 'Delete files' }).click();
  await expect(row).toBeHidden();
  // The files are deleted when the undo bar closes, 8 s after Delete.
  await expect.poll(() => storedFiles(page), { timeout: 20000 }).toEqual([]);

  await page.reload();
  await openSettingsSection(page, 'Storage and backup');
  await expect(page.getByText(USAGE)).toBeVisible();
  await expect(row).toBeHidden();
});
