// Practice live capture with the network off, once the runtime package is installed. The
// release's fixture runtime has a stand-in Pyodide loader that is enough to start live capture
// (release-fixture.mjs); the browsers supply a fake microphone.
import { expect, test } from '@playwright/test';
import { mkdtemp, readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { startPreview } from '../../web/deploy/preview.mjs';
import { assemble, writeRuntimeFixture } from './release-fixture.mjs';

test.use({
  launchOptions: [async ({ browserName }, use) => {
    if (browserName === 'chromium') await use({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] });
    else if (browserName === 'firefox') await use({ firefoxUserPrefs: { 'media.navigator.streams.fake': true, 'media.navigator.permission.disabled': true } });
    else await use({});
  }, { scope: 'worker' }],
});

test('after the runtime is installed, Practice live capture starts with the network off', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  const directory = await mkdtemp(resolve(process.env.E2E_WORK_DIR, 'release-'));
  const paths = { app: process.env.E2E_APP_DIR, docs: process.env.E2E_DOCS_DIR, runtime: resolve(directory, 'runtime'), output: resolve(directory, 'release') };
  await writeRuntimeFixture(paths.runtime, { pyodide: true });
  const assembled = assemble(paths);
  if (assembled.status !== 0) throw new Error(`Release assembly failed:\n${assembled.stderr}`);
  const release = JSON.parse(await readFile(resolve(paths.output, 'release.json'), 'utf8'));
  const preview = await startPreview({ dir: paths.output });
  let online = true;
  try {
    await page.goto(preview.url);
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
    // Opening Practice loads its targets, which installs the runtime package.
    await page.evaluate(() => { location.hash = '#practice'; });
    await expect.poll(() => page.evaluate(async id => (await fetch(`/runtime-packages/${encodeURIComponent(id)}/manifest.json`)).ok, release.runtimeId)).toBe(true);
    await preview.close();
    online = false;
    // The release's runtime on the network is unreachable: neither the closed server nor the HTTP
    // cache answers. The HTTP cache holds it only if the page loaded the runtime from there.
    expect(await page.evaluate(url => fetch(url).then(() => 'online', () => 'offline'), release.runtimeManifestUrl),
      'the runtime was loaded from the network URL rather than the installed package').toBe('offline');
    await page.reload();
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
    await page.evaluate(() => { location.hash = '#practice'; });
    const start = page.getByRole('button', { name: 'Start' });
    await expect(start).toBeEnabled();
    await start.click();
    await expect(page.getByText('Listening…')).toBeVisible();
    // A take shorter than one second of audio is not kept.
    await page.waitForTimeout(2000);
    await page.getByRole('button', { name: 'Stop' }).click();
    // Stopping keeps the take in the browser store and opens its recap.
    await expect(page.getByText('Take recap')).toBeVisible();
    await expect(page.getByText(/^0:0[2-9] practiced$/)).toBeVisible();
  } finally {
    if (online) await preview.close();
  }
});
