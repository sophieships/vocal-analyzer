// A new device downloads the analysis runtime only for an action that needs it: Home and Practice
// show their targets and exercises from the release's catalog, and starting a take downloads it.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from './browsers.mjs';
import { assembleRelease, site, startPracticeTake } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

test('opening Home and Practice requests no runtime file until a take starts', async ({ context, page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  const { release, dir } = await assembleRelease({ pyodide: true });
  const server = await site({ dir });
  const runtimeBase = release.runtimeManifestUrl.replace(/manifest\.json$/, '');
  const runtimeRequests = [];
  // The context sees requests from the page, its workers and the service worker.
  context.on('request', request => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith(runtimeBase) || pathname.startsWith('/runtime-packages/')) runtimeRequests.push(pathname);
  });
  try {
    await page.goto(server.url);
    await expect(page.locator('#home-view main')).toBeVisible();
    await page.evaluate(() => { location.hash = '#practice'; });
    await expect(page.getByRole('button', { name: 'Start' })).toBeEnabled();
    // The exercise list has loaded: it has entries beyond free practice.
    await expect.poll(() => page.getByRole('combobox', { name: 'Exercise' }).locator('option').count()).toBeGreaterThan(1);
    expect(runtimeRequests).toEqual([]);
    await startPracticeTake(page);
    await expect(page.getByText('Listening…')).toBeVisible();
    expect(runtimeRequests.some(path => path === release.runtimeManifestUrl)).toBe(true);
  } finally {
    await server.close();
  }
});
