// Updates, reloads and package storage through the real service worker and package installer.
// Each test serves its own releases on its own port, so it has a separate origin and worker.
// Opening Practice loads the targets, which installs the release's runtime package and runs one
// operation with it; the fixture runtime has no Pyodide, so the operation itself fails.
import { expect, test } from '@playwright/test';
import { cp, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { startPreview } from '../../web/deploy/preview.mjs';
import { assemble, writeRuntimeFixture } from './release-fixture.mjs';

// The application's store needs the origin private file system. Playwright's WebKit has none
// in its ephemeral contexts and drops the page's Cache Storage writes in persistent ones, so
// tests that open the runtime through the application do not run in WebKit.
const skipWithoutRuntime = browserName => test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');

// Assembles a release from the build that global-setup made, with its own fixture runtime.
async function assembleRelease(runtimeOptions, { app = process.env.E2E_APP_DIR, previous, revoke } = {}) {
  const directory = await mkdtemp(resolve(process.env.E2E_WORK_DIR, 'release-'));
  const paths = { app, docs: process.env.E2E_DOCS_DIR, runtime: resolve(directory, 'runtime'), output: resolve(directory, 'release'), previous, revoke };
  await writeRuntimeFixture(paths.runtime, runtimeOptions);
  const assembled = assemble(paths);
  if (assembled.status !== 0) throw new Error(`Release assembly failed:\n${assembled.stderr}`);
  const read = async name => JSON.parse(await readFile(resolve(paths.output, name), 'utf8'));
  return { dir: paths.output, release: await read('release.json'), shell: await read('shell-manifest.json') };
}

// Serves one release, then replaces every file with the next one at the same origin, as a
// Pages deployment does.
async function site(first) {
  let preview = await startPreview({ dir: first.dir });
  const { port } = new URL(preview.url);
  return {
    url: preview.url,
    deploy: async next => { await preview.close(); preview = await startPreview({ dir: next.dir, port: Number(port) }); },
    close: () => preview.close(),
  };
}

async function openInstalledApplication(page, url) {
  await page.goto(url);
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
}

const openPractice = page => page.evaluate(() => { location.hash = '#practice'; });

// The SHA-256 of the runtime manifest that the worker serves from the installed package, or
// null while the package is not installed.
const installedManifestSha256 = (page, id) => page.evaluate(async id => {
  const response = await fetch(`/runtime-packages/${encodeURIComponent(id)}/manifest.json`);
  if (!response.ok) return null;
  const hash = await crypto.subtle.digest('SHA-256', await response.arrayBuffer());
  return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('');
}, id);

const applicationCaches = (page, pattern = /^vocal-(shell|package)-/) => page.evaluate(async source => (await caches.keys()).filter(name => new RegExp(source).test(name)).sort(), pattern.source);
const shellCaches = page => applicationCaches(page, /^vocal-shell-/);

// True when no page holds the package's lease or installs it.
const packageUnused = (page, id) => page.evaluate(id => navigator.locks.request(`vocal-package:${id}`, { ifAvailable: true }, lock => lock !== null), id);

const waiting = page => page.evaluate(async () => Boolean((await navigator.serviceWorker.getRegistration())?.waiting));

test('a hard reload bypasses the worker, and the page is controlled again and loads the runtime', async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'Playwright can reload past the service worker only through the Chrome DevTools Protocol');
  const release = await assembleRelease();
  const server = await site(release);
  try {
    await openInstalledApplication(page, server.url);
    const loaded = page.waitForEvent('load');
    await (await page.context().newCDPSession(page)).send('Page.reload', { ignoreCache: true });
    await loaded;
    expect(await page.evaluate(() => performance.getEntriesByType('navigation')[0].workerStart)).toBe(0);
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
    await openPractice(page);
    await expect.poll(() => installedManifestSha256(page, release.release.runtimeId)).toBe(release.release.runtimeManifestSha256);
  } finally {
    await server.close();
  }
});

test('the runtime lease ends with each operation, and a damaged runtime is installed again', async ({ page, browserName }) => {
  skipWithoutRuntime(browserName);
  const release = await assembleRelease();
  const { runtimeId, runtimeManifestSha256 } = release.release;
  const server = await site(release);
  try {
    await openInstalledApplication(page, server.url);
    await openPractice(page);
    await expect.poll(() => installedManifestSha256(page, runtimeId)).toBe(runtimeManifestSha256);
    await expect.poll(() => packageUnused(page, runtimeId)).toBe(true);
    const asset = `/runtime-packages/${runtimeId}/application.zip`;
    const assetSha256 = () => page.evaluate(async path => {
      const hash = await crypto.subtle.digest('SHA-256', await (await fetch(path)).arrayBuffer());
      return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('');
    }, asset);
    const verified = await assetSha256();
    await page.evaluate(async ({ id, path }) => {
      await (await caches.open(`vocal-package-v1:${id}`)).put(path, new Response('damaged'));
    }, { id: runtimeId, path: asset });
    expect(await assetSha256()).not.toBe(verified);
    await page.reload();
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
    await openPractice(page);
    await expect.poll(assetSha256).toBe(verified);
  } finally {
    await server.close();
  }
});

// Opens release N, deploys N+1, and returns a new page of N+1 once N+1 has activated.
async function update(context, page, server, next) {
  await server.deploy(next);
  await page.reload();
  await expect.poll(() => waiting(page)).toBe(true);
  await page.close();
  const updated = await context.newPage();
  await openInstalledApplication(updated, server.url);
  expect(await updated.evaluate(() => fetch('/release.json').then(response => response.json()))).toEqual(next.release);
  return updated;
}

test('updating from release N to N+1 activates the new shell and deletes the old one', async ({ context, page }) => {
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

test('after the update to release N+1, the runtime of release N is removed', async ({ context, page, browserName }) => {
  skipWithoutRuntime(browserName);
  const first = await assembleRelease({ runtimeId: 'runtime-n', fill: 1 });
  const second = await assembleRelease({ runtimeId: 'runtime-n1', fill: 2 });
  const server = await site(first);
  try {
    await openInstalledApplication(page, server.url);
    await openPractice(page);
    await expect.poll(() => installedManifestSha256(page, 'runtime-n')).toBe(first.release.runtimeManifestSha256);
    const next = await update(context, page, server, second);
    await openPractice(next);
    await expect.poll(() => installedManifestSha256(next, 'runtime-n1')).toBe(second.release.runtimeManifestSha256);
    await expect.poll(() => applicationCaches(next)).toEqual([`vocal-package-v1:runtime-n1`, `vocal-shell-v2:${second.shell.version}`]);
  } finally {
    await server.close();
  }
});

test('release N+1 replaces a runtime that kept the identity of release N with other contents', async ({ context, page, browserName }) => {
  skipWithoutRuntime(browserName);
  const first = await assembleRelease({ fill: 3 });
  const second = await assembleRelease({ fill: 4 });
  expect(second.release.runtimeId).toBe(first.release.runtimeId);
  const server = await site(first);
  try {
    await openInstalledApplication(page, server.url);
    await openPractice(page);
    await expect.poll(() => installedManifestSha256(page, first.release.runtimeId)).toBe(first.release.runtimeManifestSha256);
    const next = await update(context, page, server, second);
    await openPractice(next);
    await expect.poll(() => installedManifestSha256(next, second.release.runtimeId)).toBe(second.release.runtimeManifestSha256);
  } finally {
    await server.close();
  }
});

test('a page of release N installs its runtime after release N+1 replaces the deployment', async ({ page, browserName }) => {
  skipWithoutRuntime(browserName);
  const first = await assembleRelease({ runtimeId: 'runtime-n', fill: 5 });
  const second = await assembleRelease({ runtimeId: 'runtime-n1', fill: 6 }, { previous: first.dir });
  const server = await site(first);
  try {
    await openInstalledApplication(page, server.url);
    await server.deploy(second);
    await openPractice(page);
    await expect.poll(() => installedManifestSha256(page, 'runtime-n')).toBe(first.release.runtimeManifestSha256);
  } finally {
    await server.close();
  }
});

// The build with every script removed from index.html: a release whose page code never runs.
async function brokenApplication() {
  const app = await mkdtemp(resolve(process.env.E2E_WORK_DIR, 'broken-app-'));
  await cp(process.env.E2E_APP_DIR, app, { recursive: true });
  const index = resolve(app, 'index.html');
  await writeFile(index, (await readFile(index, 'utf8')).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, ''));
  return app;
}

test('revoking a release whose page code fails unregisters its worker, and the deployed release takes over', async ({ context, page }) => {
  const good = await assembleRelease({ runtimeId: 'runtime-good', fill: 9 });
  const broken = await assembleRelease({ runtimeId: 'runtime-broken', fill: 10 }, { app: await brokenApplication() });
  const unrevoked = await assembleRelease({ runtimeId: 'runtime-fixed', fill: 11 }, { previous: broken.dir });
  const fixed = await assembleRelease({ runtimeId: 'runtime-fixed', fill: 11 }, { previous: broken.dir, revoke: [broken.shell.version] });
  const server = await site(good);
  const releaseId = async current => {
    await current.goto(server.url);
    return current.evaluate(() => fetch('/release.json').then(response => response.json()).then(release => release.releaseId));
  };
  try {
    await openInstalledApplication(page, server.url);
    const stranded = await update(context, page, server, broken);
    // Without a revocation, the broken release's worker keeps serving its shell.
    await server.deploy(unrevoked);
    for (let load = 0; load < 3; load++) expect(await releaseId(stranded)).toBe(broken.release.releaseId);
    await server.deploy(fixed);
    // The worker reloads open pages while the test may be reading one, so a read can fail.
    await expect(async () => expect(await releaseId(stranded)).toBe(fixed.release.releaseId)).toPass();
    await expect.poll(() => shellCaches(stranded)).toEqual([`vocal-shell-v2:${fixed.shell.version}`]);
  } finally {
    await server.close();
  }
});
