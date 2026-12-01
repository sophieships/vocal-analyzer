// Installing the analysis runtime from Settings when the origin's storage quota cannot hold it:
// the install fails before it downloads a package file, leaves no package cache and keeps the
// saved recordings, and the same install succeeds once the quota allows it.
//
// The browser profile is a persistent context, so the quota can be lifted by starting the browser
// again on the same profile. Chromium's quota is lowered through the DevTools protocol, which
// lasts until the browser closes. The limited page uses that quota in its storage estimate.
// Firefox's quota comes from its temporary storage limit, a preference that applies from launch.
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { expect, skipFirstRun, test } from './fixtures.mjs';
import { MUTED } from './browsers.mjs';
import { assembleRelease, applicationCaches, site } from './releases.mjs';
import { libraryRows, openSettings, runtimePackage } from './runtime/studio.mjs';
import { restoreBackup, reportBackup } from './seed.mjs';

// Each of the package's three files; the package is 24 MiB.
const ASSET_BYTES = 8 * 1024 * 1024;
// Chromium's quota for the origin, and Firefox's temporary storage limit (in KiB), which gives an
// origin 10 MiB. Both hold the application and a saved recording but not the package.
const CHROMIUM_QUOTA_BYTES = 12 * 1024 * 1024;
const FIREFOX_LIMIT_KIB = 16 * 1024;
// A cold Firefox start and the 24 MiB install outlast the default 5 s on a loaded machine.
const SLOW = { timeout: 20_000 };

async function launch(browserType, browserName, headless, profile, origin, { limited }) {
  // A persistent context does not take the project's launch options, so the browser is muted here.
  // Playwright sets `firefoxUserPrefs` after Firefox starts, and Firefox fixes its temporary storage
  // limit while it starts, so the limit goes into the profile's user.js, which Firefox reads at
  // startup. The profile keeps the preferences of its last launch, so lifting the limit writes the
  // default, -1.
  if (browserName === 'firefox') {
    await mkdir(profile, { recursive: true });
    await writeFile(
      join(profile, 'user.js'),
      `user_pref("dom.quotaManager.temporaryStorage.fixedLimit", ${limited ? FIREFOX_LIMIT_KIB : -1});\n`
    );
  }
  const options = MUTED[browserName];
  // The page scrolls smoothly unless motion is reduced, and the Settings section rises in on entry,
  // so the Install button moves while Playwright scrolls to it and clicks.
  const context = await browserType.launchPersistentContext(profile, {
    ...options,
    headless,
    reducedMotion: 'reduce',
  });
  await context.addInitScript(skipFirstRun);
  const page = context.pages()[0] ?? (await context.newPage());
  if (limited && browserName === 'chromium') {
    const session = await context.newCDPSession(page);
    await session.send('Storage.overrideQuotaForOrigin', {
      origin,
      quotaSize: CHROMIUM_QUOTA_BYTES,
    });
    // Chromium's static storage estimate can mask the DevTools quota even while writes enforce it.
    await context.addInitScript(
      ({ origin, quota }) => {
        if (location.origin !== origin) return;
        const estimate = navigator.storage.estimate.bind(navigator.storage);
        navigator.storage.estimate = async () => ({ ...(await estimate()), quota });
      },
      { origin, quota: CHROMIUM_QUOTA_BYTES }
    );
  }
  return { context, page };
}

// Clicks Install until the click starts an install, which sets the status at once. The storage
// lines above the package controls fill in after the controls appear and can move the button
// between Playwright's check of the click target and the click, and a click that times out can
// still arrive, so the button is clicked again only while the status still offers the install.
async function install(runtime) {
  const status = runtime.getByRole('status');
  await expect(async () => {
    if ((await status.textContent()) === 'Ready to install')
      await runtime.getByRole('button', { name: 'Install' }).click({ timeout: 5_000 });
    await expect(status).not.toHaveText('Ready to install', { timeout: 1_000 });
  }).toPass(SLOW);
}

test('an install that exceeds the storage quota fails without downloading, keeps the saved recording, and succeeds once the quota allows it', async ({
  playwright,
  browserName,
  headless,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  test.setTimeout(90_000);
  const browserType = playwright[browserName];
  const { release, dir } = await assembleRelease({ assetBytes: ASSET_BYTES });
  const server = await site({ dir });
  const origin = new URL(server.url).origin;
  const profile = test.info().outputPath('profile');
  const runtimeBase = release.runtimeManifestUrl.replace(/manifest\.json$/, '');
  const packageDownloads = [];
  let { context, page } = await launch(browserType, browserName, headless, profile, origin, {
    limited: true,
  });
  try {
    context.on('request', (request) => {
      const { pathname } = new URL(request.url());
      if (pathname.startsWith(runtimeBase) && pathname !== release.runtimeManifestUrl)
        packageDownloads.push(pathname);
    });
    await restoreBackup(page, server.url, reportBackup(['2026-09-01T00:00:00Z']));
    // Settings redraws its package controls after the import summary appears; an Install click
    // during that redraw lands on the replaced controls. A reload draws them once.
    await page.reload();
    const runtime = runtimePackage(page);
    const status = runtime.getByRole('status');
    await expect(status).toHaveText('Ready to install', SLOW);
    await install(runtime);
    await expect(status).toHaveText(
      'This browser has no room for the download. Free some space, then press Retry.',
      SLOW
    );
    await expect(runtime.getByRole('button', { name: 'Retry' })).toBeVisible();
    expect(packageDownloads).toEqual([]);
    expect(await applicationCaches(page, /^vocal-package-/)).toEqual([]);

    await page.reload();
    await openSettings(page);
    await expect(status).toHaveText('Ready to install', SLOW);
    expect(await applicationCaches(page, /^vocal-package-/)).toEqual([]);
    await page.evaluate(() => {
      location.hash = '#recordings';
    });
    await expect(libraryRows(page)).toHaveCount(1);
    await expect(libraryRows(page)).toContainText('take-1');

    await context.close();
    ({ context, page } = await launch(browserType, browserName, headless, profile, origin, {
      limited: false,
    }));
    await page.goto(`${server.url}#settings`);
    const lifted = runtimePackage(page);
    await expect(lifted.getByRole('status')).toHaveText('Ready to install', SLOW);
    await install(lifted);
    await expect(lifted.getByRole('status')).toHaveText(/^Installed\. /, SLOW);
    expect(await applicationCaches(page, /^vocal-package-/)).toHaveLength(1);
    await page.evaluate(() => {
      location.hash = '#recordings';
    });
    await expect(libraryRows(page)).toHaveCount(1);
  } finally {
    await context.close();
    await server.close();
  }
});
