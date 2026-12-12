// Updates, reloads and package storage through the real service worker and package installer.
// Each test serves its own releases on its own port, so it has a separate origin and worker.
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

test('a hard reload bypasses the worker, and the page is controlled again and analyzes without a package', async ({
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
    await expect.poll(() => installedManifestSha256(page, release.release.runtimeId)).toBeNull();
  } finally {
    await server.close();
  }
});

test('live and saved analysis never acquire or install the separate runtime', async ({
  page,
  browserName,
}) => {
  skipWithoutRuntime(browserName);
  const release = await assembleRelease();
  const { runtimeId } = release.release;
  const server = await site(release);
  try {
    await openInstalledApplication(page, server.url);
    // A running take neither installs the runtime nor leases it.
    await startPracticeTake(page);
    await takeLogged(page);
    expect(await installedManifestSha256(page, runtimeId)).toBeNull();
    expect(await packageUnused(page, runtimeId)).toBe(true);
    await stopAndSaveTake(page);
    expect(await installedManifestSha256(page, runtimeId)).toBeNull();
    expect(await packageUnused(page, runtimeId)).toBe(true);
    expect(await applicationCaches(page, /^vocal-package-/)).toEqual([]);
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

test('saving on either side of a shell update needs no separate package', async ({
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
    await expect.poll(() => installedManifestSha256(page, 'runtime-n')).toBeNull();
    const next = await update(context, page, server, second);
    await startPracticeTake(next);
    await stopAndSaveTake(next);
    await expect.poll(() => installedManifestSha256(next, 'runtime-n1')).toBeNull();
    await expect
      .poll(() => applicationCaches(next))
      .toEqual([`vocal-shell-v2:${second.shell.version}`]);
  } finally {
    await server.close();
  }
});

test('changed package contents do not affect saves through a shell update', async ({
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
    await expect.poll(() => installedManifestSha256(page, first.release.runtimeId)).toBeNull();
    const next = await update(context, page, server, second);
    await startPracticeTake(next);
    await stopAndSaveTake(next);
    await expect.poll(() => installedManifestSha256(next, second.release.runtimeId)).toBeNull();
  } finally {
    await server.close();
  }
});

test('an open tab saves a take after release N+1 replaces the deployment', async ({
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
    await expect.poll(() => installedManifestSha256(page, 'runtime-n')).toBeNull();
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
