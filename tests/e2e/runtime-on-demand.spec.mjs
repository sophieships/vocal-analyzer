// A new device downloads the analysis runtime only for an action that needs it, once the user
// agrees: saving a Practice take or opening a saved report. Practice shows its targets and exercises
// from the shared core, and a live take reads no runtime file: its analyzer is the
// application's WebAssembly module, which hears a steady 200 Hz tone (playTone in browsers.mjs).
import { expect, test } from './fixtures.mjs';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fakeMicrophone, playTone } from './browsers.mjs';
import { assembleRelease, site, takeLogged } from './releases.mjs';
import { runtimePackage } from './runtime/studio.mjs';
import { backupFile, restoreBackup, reportBackup, SPEECH_REPORT } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone() });

// The runtime files `context` requests: `list` gives each path once in request order and `count`
// every request. The context sees requests from the page, its workers and the service worker, so
// a page request that the service worker forwards is seen twice.
function watchRuntimeRequests(context, release) {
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

// Assembling a release takes as long as the runner's load makes it, so it runs before the tests'
// own time starts. Each test serves it on a port of its own, which is a new origin.
let assembled;
test.beforeAll(async ({ browserName }) => {
  // Files of a kilobyte make the runtime a few kilobytes, which the consent sheet gives in KB.
  if (browserName !== 'webkit')
    assembled = await assembleRelease({ pyodide: true, assetBytes: 1000 });
});

test('Practice offers the picker and guided plan with analyzer requests blocked', async ({
  context,
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'WebKit cannot open the application store');
  const { release, dir } = assembled;
  const server = await site({ dir });
  const requests = watchRuntimeRequests(context, release);
  const runtime = release.runtimeManifestUrl.replace(/manifest\.json$/, '');
  await context.route(
    (url) => url.pathname.startsWith(runtime) || url.pathname.startsWith('/runtime-packages/'),
    (route) => route.abort()
  );
  try {
    const picker = page.getByRole('combobox', { name: 'Exercise', exact: true });
    const plan = page.getByRole('button', { name: /^Today's session is ready/ });
    await page.goto(server.url + '#practice');
    await expect(picker.locator('option')).toHaveCount(10);
    await expect(plan).toHaveText("Today's session is ready: Balanced");
    const { config } = JSON.parse(
      await readFile(new URL('../../web/app/application/catalog.json', import.meta.url), 'utf8')
    );
    const goal = 'androgynous_reference';
    const settings = [
      {
        key: 'app-config',
        value: {
          ...config,
          goal_profile: goal,
          goal_profile_chosen: true,
          analysis_settings: { ...config.analysis_settings, goal_profile: goal },
        },
      },
    ];
    const session = {
      id: 'take-1',
      filename: 'take.wav',
      label: null,
      timestamp: '2026-10-01T10:00:00Z',
      has_audio: true,
      result: SPEECH_REPORT,
    };
    for (const [pitch, title] of [
      [{}, 'Lower pitch'],
      [{ anchor: 160, low: 165 }, 'Higher pitch'],
    ]) {
      const preferences = { target_overrides: { pitch } };
      await restoreBackup(
        page,
        server.url,
        backupFile([session], { audio: true, settings, preferences })
      );
      await page.goto(server.url + '#practice');
      await picker.selectOption('chant');
      await expect(page.locator('#practice-view .va-practice__extras')).toContainText(
        pitch.anchor ? '160 Hz' : '188.8 Hz'
      );
      // A revisit keeps today's session. A fresh page builds a plan from the restored anchor.
      await page.reload();
      await expect(plan).toHaveText("Today's session is ready: " + title);
    }
    await plan.click();
    await expect(page.getByRole('heading', { name: 'Warmup, straw hum' })).toBeVisible();
    expect(requests.list()).toEqual([]);
  } finally {
    await server.close();
  }
});

test('opening Practice and a live take request no runtime file, and Save downloads the runtime only after the user agrees', async ({
  context,
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  const { release, dir } = assembled;
  const server = await site({ dir });
  const runtimeRequests = watchRuntimeRequests(context, release);
  await playTone(context, [[200, 1]]);
  try {
    await page.goto(server.url);
    await expect(page.locator('#practice-view')).toBeVisible();
    const releaseLinks = page.locator('#release-links');
    for (const [name, url] of [
      ['Source code and licenses', release.sourcesUrl],
      ['Notices', release.noticesUrl],
    ]) {
      const link = releaseLinks.getByRole('link', { name, exact: true });
      await expect(link).toBeVisible();
      await expect(link).toHaveAttribute('href', new URL(url, server.url).href);
    }
    await page.evaluate(() => {
      location.hash = '#practice';
    });
    await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
    // The exercise list has loaded: it has entries beyond free practice.
    await expect
      .poll(() => page.getByRole('combobox', { name: 'Exercise' }).locator('option').count())
      .toBeGreaterThan(1);
    expect(runtimeRequests.list()).toEqual([]);
    // Start begins the take at once, and its analyzer hears the tone without a runtime file.
    await page.getByRole('button', { name: 'Start', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
    await expect(
      page.locator('#practice-view .va-gauge[data-metric="pitch"] .lg-value')
    ).toHaveText('200');
    // A take shorter than one second of audio is not kept.
    await takeLogged(page);
    await page.getByRole('button', { name: 'Stop', exact: true }).click();
    await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
    expect(runtimeRequests.list()).toEqual([]);
    // Save opens the consent sheet with the bytes release.json says the host sends for the
    // manifest's files, and requests only the manifest.
    await page
      .locator('.va-transport__actions')
      .getByRole('button', { name: 'Save and analyze', exact: true })
      .click();
    const sheet = page.getByRole('dialog', { name: 'Download the analyzer to this browser?' });
    const manifest = JSON.parse(await readFile(join(dir, release.runtimeManifestUrl), 'utf8'));
    const size = [...manifest.pyodide.files, manifest.parselmouth, manifest.application].reduce(
      (sum, asset) => sum + release.runtimeTransferBytes[asset.path],
      0
    );
    // The sheet rounds the size as Settings does.
    expect(size).toBeGreaterThan(1000);
    expect(size).toBeLessThan(10_000);
    const sizeText = `${(size / 1000).toFixed(1)} KB; updates download only the parts that change`;
    await expect(sheet.getByRole('term').filter({ hasText: /^Size$/ })).toBeVisible();
    await expect(sheet.getByRole('definition').filter({ hasText: sizeText })).toBeVisible();
    await expect(sheet).toContainText(
      'Vocal Analyzer runs in this browser. It measures and saves your voice on this device and uploads nothing.'
    );
    await expect(sheet).toContainText('Analyzing the takes you save and the files you add');
    await expect(sheet.getByRole('button', { name: 'Download and continue' })).toBeFocused();
    expect(runtimeRequests.list()).toEqual([release.runtimeManifestUrl]);
    await sheet.getByRole('button', { name: 'Download and continue' }).click();
    await expect(sheet).toHaveCount(0);
    // After the download the Save that asked saves the take.
    await expect(
      page.locator('#practice-view').getByRole('button', {
        name: 'Open in Recordings',
        exact: true,
      })
    ).toBeVisible();
    expect(
      runtimeRequests.list().filter((path) => path !== release.runtimeManifestUrl)
    ).not.toEqual([]);
  } finally {
    await server.close();
  }
});

test('a saved report on a device without the runtime opens only after the user agrees, and not again once it is installed', async ({
  context,
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  const { release, dir } = assembled;
  const server = await site({ dir });
  const runtimeRequests = watchRuntimeRequests(context, release);
  try {
    // Recordings imported from a backup, as on a new device.
    await restoreBackup(
      page,
      server.url,
      reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z'])
    );
    await page.evaluate(() => {
      location.hash = '#recordings';
    });
    const row = (name) =>
      page
        .getByRole('region', { name: 'Recordings' })
        .getByRole('button', { name: new RegExp(`^${name.replace('.', '\\.')} `) });
    await row('take-1').click();
    const notice = page.getByRole('dialog', { name: 'Download the analyzer to this browser?' });
    await expect(notice.getByRole('button', { name: 'Download and continue' })).toBeFocused();
    expect(runtimeRequests.list()).toEqual([release.runtimeManifestUrl]);

    // Not now leaves the page saying so, with a way to ask again, and Back returns to the library.
    await notice.getByRole('button', { name: 'Not now' }).click();
    const declined = page
      .locator('#dashboard-main .va-notice')
      .filter({ hasText: 'This reading opens with the analyzer' });
    await expect(declined).toContainText(
      'The analyzer downloads into this browser and stays there for later visits.'
    );
    await expect(declined.getByRole('button', { name: 'Download and open' })).toBeFocused();
    await expect(notice).toHaveCount(0);
    await expect(page.getByRole('region', { name: 'Player' })).toBeHidden();
    expect(runtimeRequests.list()).toEqual([release.runtimeManifestUrl]);

    await page.goBack();
    await expect(page).toHaveURL(/#recordings$/);
    await row('take-2').click();
    await expect(declined).toHaveCount(0);
    await notice.getByRole('button', { name: 'Download and continue' }).click();
    await expect(page.locator('#studio-top .va-reading__title')).toContainText('take-2');
    await expect(page.locator('#reading-name')).toHaveText('take-2');
    expect(
      runtimeRequests.list().filter((path) => path !== release.runtimeManifestUrl)
    ).not.toEqual([]);

    // Installed, the runtime opens a report after a reload without asking.
    await page.reload();
    await page.evaluate(() => {
      location.hash = '#recordings/take-1';
    });
    await expect(page.locator('#studio-top .va-reading__title')).toContainText('take-1');
    await expect(notice).toHaveCount(0);
  } finally {
    await server.close();
  }
});

async function whileReadingWaitsInSettings(page, browserName, check) {
  test.skip(browserName !== 'chromium', 'The delayed consent regression runs in Chromium');
  const server = await site(assembled);
  const manifest = new URL(assembled.release.runtimeManifestUrl, server.url).href;
  const requested = Promise.withResolvers();
  const resume = Promise.withResolvers();
  await page.context().route(manifest, async (route) => {
    requested.resolve();
    await resume.promise;
    await route.continue();
  });
  try {
    await restoreBackup(page, server.url, reportBackup(['2026-09-01T00:00:00Z']));
    await page.goto(server.url + '#recordings/take-1');
    await requested.promise;
    await page.getByRole('link', { name: 'Settings', exact: true }).click();
    await expect(page.getByRole('group', { name: 'Resonance unit' })).toBeVisible();
    const response = page.waitForResponse(manifest);
    resume.resolve();
    await (await response).finished();
    const sheet = page.getByRole('dialog', { name: 'Download the analyzer to this browser?' });
    await expect(sheet.waitFor({ state: 'attached', timeout: 1000 })).rejects.toThrow('Timeout');
    await expect(page.locator('#settings-view')).not.toHaveAttribute('inert', '');
    await check(sheet);
  } finally {
    resume.resolve();
    await server.close();
  }
}

test('delayed reading consent cannot interrupt Settings after navigation', async ({
  page,
  browserName,
}) => {
  await whileReadingWaitsInSettings(page, browserName, async (sheet) => {
    await page.goBack();
    await expect(sheet).toBeVisible();
  });
});

test('Back opens the saved reading without consent after installing the analyzer in Settings', async ({
  page,
  browserName,
}) => {
  await whileReadingWaitsInSettings(page, browserName, async (sheet) => {
    const runtime = runtimePackage(page);
    await runtime.getByRole('button', { name: 'Install' }).click();
    await expect(runtime.getByRole('status')).toHaveText(/^Installed\. /);
    await page.goBack();
    await expect(page.locator('#reading-name')).toHaveText('take-1');
    await expect(sheet).toHaveCount(0);
  });
});
