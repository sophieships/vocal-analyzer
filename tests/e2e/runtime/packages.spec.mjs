// The analysis runtime is the package the release offers in Settings: it installs there, an
// analysis uses it, and removing it deletes its files from the browser's storage.
import { expect, test } from '@playwright/test';
import { applicationCaches } from '../releases.mjs';
import { SPEECH_WAV, analyze, expectSpeechMedian, openSettings, runtimePackage } from './studio.mjs';

const usage = page => page.evaluate(async () => (await navigator.storage.estimate()).usage);

test('the analysis runtime installs from Settings, analyzes, and removing it frees its storage', async ({ page, browserName }) => {
  await page.goto(process.env.E2E_ORIGIN);
  await openSettings(page);
  const runtime = runtimePackage(page);
  const status = runtime.getByRole('status');
  await expect(status).toHaveText('Ready to install');
  await runtime.getByRole('button', { name: 'Install' }).click();
  // Settings draws the package again once it is installed, with the space it takes.
  await expect(runtime).toContainText(/Removing the analysis runtime frees [\d.]+\s*MB\./);
  await expect(status).toHaveText(/^Installed · [\d.]+\s*MB download · [\d.]+\s*MB of files on this device$/);
  const downloadBytes = Number(/([\d.]+)\s*MB download/.exec(await status.textContent())[1]) * 1e6;
  expectSpeechMedian(await analyze(page, SPEECH_WAV));
  await openSettings(page);
  const installed = await usage(page);
  await runtime.getByRole('button', { name: 'Remove package' }).click();
  await expect(status).toHaveText('Ready to install');
  expect(await applicationCaches(page, /^vocal-package-/)).toEqual([]);
  if (browserName === 'chromium') {
    // Chromium deletes a removed cache's files once no running script holds it open. The
    // service worker that served the package still does until it stops, which Chromium does
    // after it has been idle, and Playwright keeps it running; stop it as Chromium would.
    const session = await page.context().newCDPSession(page);
    await session.send('ServiceWorker.enable');
    await session.send('ServiceWorker.stopAllWorkers');
  }
  // At least half of the downloaded size is freed; browsers estimate usage, not count it exactly.
  await expect.poll(() => usage(page)).toBeLessThan(installed - downloadBytes / 2);
});
