// Releases assembled during a test and served one after another at one origin, as Pages
// deployments replace a site, and what a page reads about the installed shell and runtime.
import { expect as baseExpect } from '@playwright/test';
import { mkdtemp, readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { startPreview } from '../../web/deploy/preview.mjs';
import { assemble, writeRuntimeCopy, writeRuntimeFixture } from './release-fixture.mjs';

// Waits on what a page shows or stores, bounded only by the test's timeout. Installing a shell or a
// package, starting the application and capturing audio take as long as the runner's CPU load
// makes them, so the 5 s default of each assertion would fail a test that is still progressing.
export const expect = baseExpect.configure({ timeout: 0 });

// Assembles a release from the build that global-setup made. Its runtime is a fixture made with
// `runtimeOptions`, or, with `runtimeSource`, a copy of that distribution under
// `runtimeOptions.runtimeId`.
export async function assembleRelease(
  runtimeOptions,
  { app = process.env.E2E_APP_DIR, previous, revoke, runtimeSource } = {}
) {
  const directory = await mkdtemp(resolve(process.env.E2E_WORK_DIR, 'release-'));
  const paths = {
    app,
    docs: process.env.E2E_DOCS_DIR,
    runtime: resolve(directory, 'runtime'),
    output: resolve(directory, 'release'),
    previous,
    revoke,
  };
  if (runtimeSource) await writeRuntimeCopy(runtimeSource, paths.runtime, runtimeOptions.runtimeId);
  else await writeRuntimeFixture(paths.runtime, runtimeOptions);
  const assembled = assemble(paths);
  if (assembled.status !== 0) throw new Error(`Release assembly failed:\n${assembled.stderr}`);
  return readRelease(paths.output);
}

export async function readRelease(dir) {
  const read = async (name) => JSON.parse(await readFile(resolve(dir, name), 'utf8'));
  return { dir, release: await read('release.json'), shell: await read('shell-manifest.json') };
}

// Serves one release, then replaces every file with the next one at the same origin, as a
// Pages deployment does. `onRequest` and `cspReportUri` are passed to startPreview.
export async function site(first, { onRequest, cspReportUri } = {}) {
  let preview = await startPreview({ dir: first.dir, onRequest, cspReportUri });
  const { port } = new URL(preview.url);
  let open = true;
  return {
    url: preview.url,
    deploy: async (next) => {
      await preview.close();
      preview = await startPreview({ dir: next.dir, port: Number(port), onRequest, cspReportUri });
    },
    close: async () => {
      if (open) await preview.close();
      open = false;
    },
  };
}

// Resolves once a service worker controls the page. Navigations here wait for this rather than
// the page's load event, which under CPU load comes many seconds after the worker took control.
export const controlled = (page) =>
  page.evaluate(
    () =>
      navigator.serviceWorker.controller !== null ||
      new Promise((resolve) =>
        navigator.serviceWorker.addEventListener('controllerchange', () => resolve(true), {
          once: true,
        })
      )
  );

export async function openInstalledApplication(page, url) {
  await page.goto(url, { waitUntil: 'commit' });
  await controlled(page);
}

// A new browser context skips first run (fixtures.mjs) and so starts on tracking only, with no
// bands. Chooses Feminine reference in Settings, as a person would, and returns to the page it was
// called from once the choice has saved.
export async function chooseFeminineReference(page) {
  const from = await page.evaluate(() => location.hash);
  await page.evaluate(() => {
    location.hash = '#settings';
  });
  const radio = page.getByRole('radio', { name: 'Feminine reference', exact: true });
  await expect(radio).toBeVisible();
  if ((await radio.getAttribute('aria-checked')) !== 'true') {
    await radio.click();
    await expect(
      page.locator('.va-settings-profile .va-settings__section-head [role="status"]')
    ).toHaveText('Saved');
  }
  await page.evaluate((hash) => {
    location.hash = hash;
  }, from);
}

// Starts a Practice take with Feminine reference chosen and waits until it runs. The take needs no
// runtime: its live analyzer is the application's WebAssembly core. Needs a browser with a fake
// microphone.
export async function startPracticeTake(page) {
  await chooseFeminineReference(page);
  await page.evaluate(() => {
    location.hash = '#practice';
  });
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await start.click();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
}

// Once the take log holds two seconds (a take shorter than one second of audio is not kept), stops
// the running Practice take and presses the recap's Save and analyze. Saving analyzes the take, so
// on a device without the runtime Save first asks for the download; this agrees, and the take
// saves once the download has finished.
export async function stopAndSaveTake(page) {
  await takeLogged(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await page
    .locator('.va-transport__actions')
    .getByRole('button', { name: 'Save and analyze', exact: true })
    .click();
  const saved = page
    .locator('#practice-view')
    .getByRole('button', { name: 'Open in Recordings', exact: true });
  await agreeToRuntimeDownload(page, saved);
  await expect(saved).toBeVisible();
}

// Chooses `label` through one of Practice's choice chips, named `title` (the running header's
// "Feedback"): opens the chip's sheet and presses the option, as a person does.
export async function chooseChipOption(page, title, label) {
  await page.getByRole('button', { name: new RegExp(`^${title}: `) }).click();
  await page
    .getByRole('dialog', { name: title })
    .getByRole('button', { name: label, exact: true })
    .click();
  await expect(page.getByRole('button', { name: `${title}: ${label}`, exact: true })).toBeVisible();
}

// Opens Take settings from the transport's Settings button and returns the sheet.
export async function openTakeSettings(page) {
  await page.getByRole('button', { name: 'Take settings', exact: true }).click();
  const sheet = page.getByRole('dialog', { name: 'Take settings' });
  await expect(sheet).toBeVisible();
  return sheet;
}

// Chooses `label` in Take settings' group named `group` ("Show", "Feedback") and closes the sheet.
export async function chooseTakeSetting(page, group, label) {
  const sheet = await openTakeSettings(page);
  const option = sheet
    .getByRole('group', { name: group })
    .getByRole('button', { name: label, exact: true });
  await option.click();
  await expect(option).toHaveAttribute('aria-pressed', 'true');
  await sheet.getByRole('button', { name: 'Close', exact: true }).click();
  await expect(sheet).toBeHidden();
}

// Seconds of live-take audio the take log has written, the longest take if several are logged.
// Practice takes and browser-release recordings share the one take log. The log writes every
// 500 ms, so a take whose log holds N seconds has recorded at least N. Opening an absent database
// would create it without its stores, so the check comes first.
export const loggedTakeSeconds = (page) =>
  page.evaluate(async () => {
    if (!(await indexedDB.databases()).some(({ name }) => name === 'vocal-analyzer-takes'))
      return 0;
    const done = (request) =>
      new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const db = await done(indexedDB.open('vocal-analyzer-takes'));
    try {
      if (!db.objectStoreNames.contains('takes')) return 0;
      const rows = await done(db.transaction('takes').objectStore('takes').getAll());
      return Math.max(0, ...rows.map((row) => row.sampleCount / row.sampleRate));
    } finally {
      db.close();
    }
  });

// Waits until the take log holds `seconds` of audio. A capture starved by the runner's load delivers
// its audio late, so the wait runs on the test's timeout rather than an assertion's 5 s.
export const takeLogged = (page, seconds = 2) =>
  expect.poll(() => loggedTakeSeconds(page)).toBeGreaterThanOrEqual(seconds);

// An action that needs the runtime first opens the consent sheet, unless the runtime is installed
// or the page already asked. Agrees when the sheet opens, with `pressAgree` (a click unless
// given), and waits until the download's notice has gone, after which the action goes ahead;
// `started` shows once the action went ahead without asking. True when it agreed.
export async function agreeToRuntimeDownload(page, started, pressAgree = (agree) => agree.click()) {
  const agree = page
    .getByRole('dialog', { name: 'Download the analyzer to this browser?' })
    .getByRole('button', { name: 'Download and continue' });
  await expect(agree.or(started).filter({ visible: true }).first()).toBeVisible();
  if (!(await agree.isVisible())) return false;
  await pressAgree(agree);
  await expect(
    page.locator('.va-notice').filter({ hasText: 'Downloading the analyzer' })
  ).toHaveCount(0, { timeout: 60_000 });
  return true;
}

// The SHA-256 of the runtime manifest that the worker serves from the installed package, or
// null while the package is not installed.
export const installedManifestSha256 = (page, id) =>
  page.evaluate(async (id) => {
    const response = await fetch(`/runtime-packages/${encodeURIComponent(id)}/manifest.json`);
    if (!response.ok) return null;
    const hash = await crypto.subtle.digest('SHA-256', await response.arrayBuffer());
    return Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, '0')).join('');
  }, id);

export const applicationCaches = (page, pattern = /^vocal-(shell|package)-/) =>
  page.evaluate(
    async (source) => (await caches.keys()).filter((name) => new RegExp(source).test(name)).sort(),
    pattern.source
  );
export const shellCaches = (page) => applicationCaches(page, /^vocal-shell-/);

// True when no page holds the package's lease or installs it.
export const packageUnused = (page, id) =>
  page.evaluate(
    (id) =>
      navigator.locks.request(
        `vocal-package:${id}`,
        { ifAvailable: true },
        (lock) => lock !== null
      ),
    id
  );

const waiting = (page) =>
  page.evaluate(async () => Boolean((await navigator.serviceWorker.getRegistration())?.waiting));
const controllerVersion = (page) =>
  page.evaluate(() =>
    new URL(navigator.serviceWorker.controller.scriptURL).searchParams.get('version')
  );

// Opens release N, deploys N+1, and returns a new page of N+1 once N+1 has activated.
export async function update(context, page, server, next) {
  await server.deploy(next);
  await page.reload({ waitUntil: 'commit' });
  await expect.poll(() => waiting(page)).toBe(true);
  await page.close();
  // N+1 activates once no page of N is open. The browser may still let N answer a page opened
  // just after the close; that page is a page of N and keeps N+1 waiting, so it is closed and
  // opened again until N+1 controls it.
  let updated;
  await expect(async () => {
    await updated?.close();
    updated = await context.newPage();
    await openInstalledApplication(updated, server.url);
    expect(await controllerVersion(updated)).toBe(next.shell.version);
  }).toPass();
  expect(
    await updated.evaluate(() => fetch('/release.json').then((response) => response.json()))
  ).toEqual(next.release);
  return updated;
}

// The runtime files `context` requests: `list` gives each path once in request order and `count`
// every request. The context sees requests from the page, its workers and the service worker, so
// a page request that the service worker forwards is seen twice.
export function watchRuntimeRequests(context, release) {
  const runtimeBase = release.runtimeManifestUrl.replace(/manifest\.json$/, '');
  const paths = new Set();
  let count = 0;
  context.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith(runtimeBase) || pathname.startsWith('/runtime-packages/')) {
      paths.add(pathname);
      count += 1;
    }
  });
  return { list: () => [...paths], count: () => count };
}
