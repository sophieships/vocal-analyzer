// The analysis runtime is the package the release offers in Settings: it installs there, an
// analysis uses it, and removing it deletes its files from the browser's storage.
import { expect, test } from '../fixtures.mjs';
import { applicationCaches } from '../releases.mjs';
import {
  SPEECH_WAV,
  analyze,
  expectSpeechMedian,
  libraryRows,
  openSettings,
  runtimePackage,
} from './studio.mjs';

const usage = (page) => page.evaluate(async () => (await navigator.storage.estimate()).usage);

test('the analyzer installs from Settings, analyzes, and removing it frees its storage', async ({
  page,
  browserName,
}) => {
  await page.goto(process.env.E2E_ORIGIN);
  await openSettings(page);
  const runtime = runtimePackage(page);
  const status = runtime.getByRole('status');
  await expect(status).toHaveText('Ready to install');
  await runtime.getByRole('button', { name: 'Install' }).click();
  // Settings draws the package again once it is installed, with the space it takes.
  await expect(runtime).toContainText(/Removing the analyzer frees [\d.]+\s*MB\./);
  await expect(status).toHaveText(
    /^Installed\. [\d.]+\s*MB download, [\d.]+\s*MB on this device\.$/
  );
  const downloadBytes = Number(/([\d.]+)\s*MB download/.exec(await status.textContent())[1]) * 1e6;
  expectSpeechMedian(await analyze(page, SPEECH_WAV));
  await openSettings(page);
  const installed = await usage(page);
  await runtime.getByRole('button', { name: 'Remove', exact: true }).click();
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

test('after Remove, reloading and browsing the library does not download the runtime; the next analysis does', async ({
  context,
  page,
}) => {
  await page.goto(process.env.E2E_ORIGIN);
  expectSpeechMedian(await analyze(page, SPEECH_WAV));
  await openSettings(page);
  const runtime = runtimePackage(page);
  await runtime.getByRole('button', { name: 'Remove', exact: true }).click();
  await expect(runtime.getByRole('status')).toHaveText('Ready to install');
  const release = await page.evaluate(async () => (await fetch('/release.json')).json());
  const runtimeFiles = new URL('.', new URL(release.runtimeManifestUrl, process.env.E2E_ORIGIN))
    .href;
  const downloads = [];
  context.on('request', (request) => {
    if (request.url().startsWith(runtimeFiles)) downloads.push(request.url());
  });

  await page.evaluate(() => {
    location.hash = '#recordings';
  });
  await page.reload();
  // The library has listed the saved recording.
  await expect(libraryRows(page)).toHaveCount(1);
  await expect(libraryRows(page).getByRole('button', { name: 'Delete cmu-slt-a0001' })).toHaveCount(
    1
  );
  await openSettings(page);
  await expect(runtime.getByRole('status')).toHaveText('Ready to install');
  // Recordings opened the latest recording before the reload and put it in the URL, so the reload
  // opens it again. With the runtime removed the reading asks before downloading it, and the
  // question reads the download size from the runtime's manifest. No other runtime file is fetched.
  expect(downloads.filter((url) => !url.endsWith('/manifest.json'))).toEqual([]);
  expect(await applicationCaches(page, /^vocal-package-/)).toEqual([]);

  expectSpeechMedian(await analyze(page, SPEECH_WAV));
  expect(downloads).toContain(new URL(release.runtimeManifestUrl, process.env.E2E_ORIGIN).href);
});
