// A new device downloads the analysis runtime only for an action that needs it: Home and Practice
// show their targets and exercises from the release's catalog, and starting a take downloads it
// once the user agrees to the download.
import { expect, test } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fakeMicrophone } from './browsers.mjs';
import { assembleRelease, site } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

// The runtime files `context` requests, each path once in request order. The context sees
// requests from the page, its workers and the service worker, so a page request that the
// service worker forwards is seen twice.
function watchRuntimeRequests(context, release) {
  const runtimeBase = release.runtimeManifestUrl.replace(/manifest\.json$/, '');
  const paths = new Set();
  context.on('request', request => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith(runtimeBase) || pathname.startsWith('/runtime-packages/')) paths.add(pathname);
  });
  return { list: () => [...paths] };
}

test('opening Home and Practice requests no runtime file, and Start downloads the runtime only after the user agrees', async ({ context, page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  const { release, dir } = await assembleRelease({ pyodide: true });
  const server = await site({ dir });
  const runtimeRequests = watchRuntimeRequests(context, release);
  try {
    await page.goto(server.url);
    await expect(page.locator('#home-view main')).toBeVisible();
    await page.evaluate(() => { location.hash = '#practice'; });
    await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
    // The exercise list has loaded: it has entries beyond free practice.
    await expect.poll(() => page.getByRole('combobox', { name: 'Exercise' }).locator('option').count()).toBeGreaterThan(1);
    expect(runtimeRequests.list()).toEqual([]);
    await page.getByRole('button', { name: 'Start', exact: true }).click();
    // Start discloses the download with the size its manifest gives, and requests only the manifest.
    const notice = page.getByRole('region', { name: 'Analysis runtime download' });
    await expect(notice).toContainText('Analyzing your voice needs the analysis runtime');
    await expect(notice).toContainText('Your recordings are analyzed in this browser and saved on this device; they are not uploaded.');
    await expect(notice).toContainText(/pitch .* resonance .* expressiveness/);
    const manifest = JSON.parse(await readFile(join(dir, release.runtimeManifestUrl), 'utf8'));
    const size = [...manifest.pyodide.files, manifest.parselmouth, manifest.application].reduce((sum, asset) => sum + asset.size_bytes, 0);
    await expect(notice.locator('data')).toHaveAttribute('value', String(size));
    expect(runtimeRequests.list()).toEqual([release.runtimeManifestUrl]);
    await expect(page.getByText('Listening…')).toHaveCount(0);
    await notice.getByRole('button', { name: 'Download and start' }).click();
    await expect(page.getByText('Listening…')).toBeVisible();
    await expect(notice).toHaveCount(0);
    expect(runtimeRequests.list().filter(path => path !== release.runtimeManifestUrl)).not.toEqual([]);
  } finally {
    await server.close();
  }
});
