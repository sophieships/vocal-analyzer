// A recording whose analysis failed exists only as a job (web/app/storage/README.md). A backup
// keeps it with its audio, so it comes back under "Needs attention" after the browser's site
// data is cleared and the backup is imported.
import { expect, test } from '@playwright/test';
import { agreeToRuntimeDownload } from './releases.mjs';
import { silentWav, skipWithoutFileSystem } from './seed.mjs';

const recordingSizes = page => page.evaluate(async () => {
  const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle('vocal-analyzer');
  const sizes = [];
  for await (const handle of directory.values()) if (handle.kind === 'file') sizes.push((await handle.getFile()).size);
  return sizes;
});

test('a failed upload and its recording survive export, clearing site data and import', async ({ page }) => {
  await skipWithoutFileSystem(page, process.env.E2E_ORIGIN);
  await page.goto(`${process.env.E2E_ORIGIN}/#analyze`);
  await page.locator('#file-input').setInputFiles({ ...silentWav(), name: 'failed-take.wav' });
  // The fixture runtime has no Pyodide, so the analysis fails once the runtime is downloaded.
  await agreeToRuntimeDownload(page, 'analyze', page.locator('#status-text').filter({ hasText: /recording|analy/i }));
  const library = page.getByRole('complementary', { name: 'Recording library' });
  await expect(library.getByText('Needs attention')).toBeVisible({ timeout: 60_000 });
  await expect(library.getByRole('button', { name: 'Try again failed-take.wav' })).toBeVisible();

  await page.evaluate(() => { location.hash = '#settings'; });
  await expect(page.getByText(/^(Using .+|This browser does not report how much storage Vocal Analyzer uses\.)$/)).toBeVisible();
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  const backup = test.info().outputPath('failed-upload.vab');
  await (await downloaded).saveAs(backup);

  // The help pages do not open the store, so its database can be deleted from there.
  await page.goto(`${process.env.E2E_ORIGIN}/docs/`);
  await page.evaluate(async () => {
    await new Promise((resolve, reject) => {
      const deleting = indexedDB.deleteDatabase('vocal-analyzer');
      deleting.onsuccess = resolve;
      deleting.onerror = () => reject(deleting.error);
      deleting.onblocked = () => reject(new Error('The store is still open.'));
    });
    await (await navigator.storage.getDirectory()).removeEntry('vocal-analyzer', { recursive: true });
  });

  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  await page.getByLabel('Backup file').setInputFiles(backup);
  await expect(page.getByText(/^Imported 1 recording\./)).toBeVisible();
  // The silent recording is a 44-byte header and 32,000 bytes of samples.
  expect(await recordingSizes(page)).toEqual([32_044]);
  await page.evaluate(() => { location.hash = '#analyze'; });
  await expect(library.getByText('Needs attention')).toBeVisible();
  await expect(library.getByRole('button', { name: 'Try again failed-take.wav' })).toBeVisible();
});
