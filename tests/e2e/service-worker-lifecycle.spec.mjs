// Updates, reloads and package storage through the real service worker and package installer.
// Each test serves its own releases on its own port, so it has a separate origin and worker.
// Saving a Practice take installs the release's runtime package, once the test agrees to the
// download, and leases it for the take's analysis. A live take runs the application's WebAssembly
// analyzer, which needs no package.
import { test } from './fixtures.mjs';
import { cp, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fakeMicrophone } from './browsers.mjs';
import {
  applicationCaches,
  assembleRelease,
  controlled,
  expect,
  installedManifestSha256,
  openInstalledApplication,
  packageUnused,
  shellCaches,
  site,
  startPracticeTake,
  stopAndSaveTake,
  takeLogged,
  update,
} from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

// The application's store needs the origin private file system. Playwright's WebKit has none
// in its ephemeral contexts and drops the page's Cache Storage writes in persistent ones, so
// tests that open the runtime through the application do not run in WebKit.
const skipWithoutRuntime = (browserName) =>
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );

test('a hard reload bypasses the worker, and the page is controlled again and loads the runtime', async ({
  page,
  browserName,
}) => {
  test.skip(
    browserName !== 'chromium',
    'Playwright can reload past the service worker only through the Chrome DevTools Protocol'
  );
  const release = await assembleRelease();
  const server = await site(release);
  try {
    await openInstalledApplication(page, server.url);
    const loaded = page.waitForEvent('load');
    await (await page.context().newCDPSession(page)).send('Page.reload', { ignoreCache: true });
    await loaded;
    expect(
      await page.evaluate(() => performance.getEntriesByType('navigation')[0].workerStart)
    ).toBe(0);
    await controlled(page);
    await startPracticeTake(page);
    await stopAndSaveTake(page);
    await expect
      .poll(() => installedManifestSha256(page, release.release.runtimeId))
      .toBe(release.release.runtimeManifestSha256);
  } finally {
    await server.close();
  }
});

test('a live take holds no runtime lease, the lease ends with each analysis, and a damaged runtime is installed again', async ({
  page,
  browserName,
}) => {
  skipWithoutRuntime(browserName);
  const release = await assembleRelease();
  const { runtimeId, runtimeManifestSha256 } = release.release;
  const server = await site(release);
  try {
    await openInstalledApplication(page, server.url);
    // A running take neither installs the runtime nor leases it.
    await startPracticeTake(page);
    await takeLogged(page);
    expect(await installedManifestSha256(page, runtimeId)).toBeNull();
    expect(await packageUnused(page, runtimeId)).toBe(true);
    // Saving the take installs the runtime for its analysis, whose lease ends with it.
    await stopAndSaveTake(page);
    await expect.poll(() => installedManifestSha256(page, runtimeId)).toBe(runtimeManifestSha256);
    await expect.poll(() => packageUnused(page, runtimeId)).toBe(true);
    const asset = `/runtime-packages/${runtimeId}/application.zip`;
    const assetSha256 = () =>
      page.evaluate(async (path) => {
        const hash = await crypto.subtle.digest('SHA-256', await (await fetch(path)).arrayBuffer());
        return Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, '0')).join(
          ''
        );
      }, asset);
    const verified = await assetSha256();
    await page.evaluate(
      async ({ id, path }) => {
        await (await caches.open(`vocal-package-v1:${id}`)).put(path, new Response('damaged'));
      },
      { id: runtimeId, path: asset }
    );
    expect(await assetSha256()).not.toBe(verified);
    await page.reload({ waitUntil: 'commit' });
    await controlled(page);
    // The next saved take's analysis leases the runtime, which installs the damaged file again.
    await startPracticeTake(page);
    await stopAndSaveTake(page);
    await expect.poll(assetSha256).toBe(verified);
  } finally {
    await server.close();
  }
});

test('updating from release N to N+1 activates the new shell and deletes the old one', async ({
  context,
  page,
}) => {
  const first = await assembleRelease({ runtimeId: 'runtime-n', fill: 7 });
  const second = await assembleRelease({ runtimeId: 'runtime-n1', fill: 8 });
  const server = await site(first);
  try {
    await openInstalledApplication(page, server.url);
    expect(await shellCaches(page)).toEqual([`vocal-shell-v2:${first.shell.version}`]);
    const next = await update(context, page, server, second);
    await expect.poll(() => shellCaches(next)).toEqual([`vocal-shell-v2:${second.shell.version}`]);
  } finally {
    await server.close();
  }
});

test('after the update to release N+1, the runtime of release N is removed', async ({
  context,
  page,
  browserName,
}) => {
  skipWithoutRuntime(browserName);
  const first = await assembleRelease({ runtimeId: 'runtime-n', fill: 1 });
  const second = await assembleRelease({ runtimeId: 'runtime-n1', fill: 2 });
  const server = await site(first);
  try {
    await openInstalledApplication(page, server.url);
    await startPracticeTake(page);
    await stopAndSaveTake(page);
    await expect
      .poll(() => installedManifestSha256(page, 'runtime-n'))
      .toBe(first.release.runtimeManifestSha256);
    const next = await update(context, page, server, second);
    await startPracticeTake(next);
    await stopAndSaveTake(next);
    await expect
      .poll(() => installedManifestSha256(next, 'runtime-n1'))
      .toBe(second.release.runtimeManifestSha256);
    await expect
      .poll(() => applicationCaches(next))
      .toEqual([`vocal-package-v1:runtime-n1`, `vocal-shell-v2:${second.shell.version}`]);
  } finally {
    await server.close();
  }
});

test('release N+1 replaces a runtime that kept the identity of release N with other contents', async ({
  context,
  page,
  browserName,
}) => {
  skipWithoutRuntime(browserName);
  const first = await assembleRelease({ fill: 3 });
  const second = await assembleRelease({ fill: 4 });
  expect(second.release.runtimeId).toBe(first.release.runtimeId);
  const server = await site(first);
  try {
    await openInstalledApplication(page, server.url);
    await startPracticeTake(page);
    await stopAndSaveTake(page);
    await expect
      .poll(() => installedManifestSha256(page, first.release.runtimeId))
      .toBe(first.release.runtimeManifestSha256);
    const next = await update(context, page, server, second);
    await startPracticeTake(next);
    await stopAndSaveTake(next);
    await expect
      .poll(() => installedManifestSha256(next, second.release.runtimeId))
      .toBe(second.release.runtimeManifestSha256);
  } finally {
    await server.close();
  }
});

test('a page of release N installs its runtime after release N+1 replaces the deployment', async ({
  page,
  browserName,
}) => {
  skipWithoutRuntime(browserName);
  const first = await assembleRelease({ runtimeId: 'runtime-n', fill: 5 });
  const second = await assembleRelease(
    { runtimeId: 'runtime-n1', fill: 6 },
    { previous: first.dir }
  );
  const server = await site(first);
  try {
    await openInstalledApplication(page, server.url);
    await server.deploy(second);
    await startPracticeTake(page);
    await stopAndSaveTake(page);
    await expect
      .poll(() => installedManifestSha256(page, 'runtime-n'))
      .toBe(first.release.runtimeManifestSha256);
  } finally {
    await server.close();
  }
});

// The build with every script removed from index.html: a release whose page code never runs.
async function brokenApplication() {
  const app = await mkdtemp(resolve(process.env.E2E_WORK_DIR, 'broken-app-'));
  await cp(process.env.E2E_APP_DIR, app, { recursive: true });
  const index = resolve(app, 'index.html');
  await writeFile(
    index,
    (await readFile(index, 'utf8')).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '')
  );
  return app;
}

test('revoking a release whose page code fails unregisters its worker, and the deployed release takes over', async ({
  context,
  page,
}) => {
  const good = await assembleRelease({ runtimeId: 'runtime-good', fill: 9 });
  const broken = await assembleRelease(
    { runtimeId: 'runtime-broken', fill: 10 },
    { app: await brokenApplication() }
  );
  const unrevoked = await assembleRelease(
    { runtimeId: 'runtime-fixed', fill: 11 },
    { previous: broken.dir }
  );
  const fixed = await assembleRelease(
    { runtimeId: 'runtime-fixed', fill: 11 },
    { previous: broken.dir, revoke: [broken.shell.version] }
  );
  const server = await site(good);
  const releaseId = async (current) => {
    await current.goto(server.url, { waitUntil: 'commit' });
    return current.evaluate(() =>
      fetch('/release.json')
        .then((response) => response.json())
        .then((release) => release.releaseId)
    );
  };
  try {
    await openInstalledApplication(page, server.url);
    const stranded = await update(context, page, server, broken);
    // Without a revocation, the broken release's worker keeps serving its shell.
    await server.deploy(unrevoked);
    for (let load = 0; load < 3; load++)
      expect(await releaseId(stranded)).toBe(broken.release.releaseId);
    await server.deploy(fixed);
    // The worker reloads open pages while the test may be reading one, so a read can fail.
    await expect(async () =>
      expect(await releaseId(stranded)).toBe(fixed.release.releaseId)
    ).toPass();
    await expect
      .poll(() => shellCaches(stranded))
      .toEqual([`vocal-shell-v2:${fixed.shell.version}`]);
  } finally {
    await server.close();
  }
});
