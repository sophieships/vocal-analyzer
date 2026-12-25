// Restores a backup in an assembled browser release and exports it again, through the same
// buttons a person presses (README.md). exchange.py makes the first file and reads the second.
//
//     node exchange-browser.mjs <checkout with node_modules> <release folder> <in.vab> <out.vab>
//
// The checkout is an argument because the releases under rehearsal are built in checkouts of
// their own. Prints one JSON line: what the page said, how long each step took and any page error.
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [checkout, release, input, output] = process.argv.slice(2).map((path) => resolve(path));
const { chromium } = createRequire(resolve(checkout, 'package.json'))('@playwright/test');
const { startPreview } = await import(
  pathToFileURL(resolve(checkout, 'web/deploy/preview.mjs')).href
);

const preview = await startPreview({ dir: release });
// A preinstalled browser can be another build than this Playwright asks for.
const browser = await chromium.launch({ executablePath: process.env.E2E_CHROMIUM || undefined });
const said = { errors: [] };
try {
  const context = await browser.newContext({ acceptDownloads: true });
  await context.addInitScript(() => {
    try {
      localStorage.setItem('va-first-run', 'skipped');
    } catch {}
  });
  const page = await context.newPage();
  page.on('pageerror', (error) => said.errors.push(String(error)));
  await page.goto(`${preview.url}#settings`);
  let started = Date.now();
  await page.getByLabel('Backup file').setInputFiles(input);
  // The sheet's Restore button appears when the dry run ends; a refusal shows an alert instead.
  const sheet = page.getByRole('dialog');
  await sheet.waitFor({ timeout: 90_000 }).catch(async (error) => {
    said.page = (await page.locator('main').innerText()).slice(-1500);
    throw error;
  });
  said.sheet = (await sheet.innerText()).replace(/\s+/g, ' ');
  await sheet.getByRole('button', { name: /^Restore/ }).click();
  const done = page.getByText(/^Restored \d+/).first();
  await done.waitFor({ timeout: 90_000 }).catch(async (error) => {
    said.page = (await page.locator('body').innerText()).slice(-1500);
    throw error;
  });
  said.restored = await done.innerText();
  said.restoreMs = Date.now() - started;
  started = Date.now();
  const downloaded = page.waitForEvent('download', { timeout: 90_000 });
  await page.getByRole('button', { name: 'Export backup' }).click();
  await (await downloaded).saveAs(output);
  said.exportMs = Date.now() - started;
} catch (error) {
  said.failed = String(error).slice(0, 600);
  process.exitCode = 1;
} finally {
  await browser.close();
  await preview.close();
}
console.log(JSON.stringify(said));
