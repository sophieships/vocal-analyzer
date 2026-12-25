// The ten tasks a person most needs to finish, in every engine at desktop and phone sizes. The
// analyzer is the fixture runtime's stand-in, which answers every recording with one stored
// report, so a reading here shows that a recording was saved and presented, not that its numbers
// are right. Live pitch comes from the application's own WebAssembly core.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { expect, sidewaysScroll, speak, test } from './engines.mjs';
import { skipFirstRun } from '../fixtures.mjs';
import {
  assembleRelease,
  chooseFeminineReference,
  openInstalledApplication,
  site,
  stopAndSaveTake,
  takeLogged,
} from '../releases.mjs';
import { SPEECH_MP3, SPEECH_WAV, expectPlayback, libraryRows, upload } from '../runtime/studio.mjs';
import {
  SPEECH_REPORT,
  openSettingsSection,
  reportBackup,
  restoreBackup,
  storedAudio,
} from '../seed.mjs';

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease({ pyodide: true, analysis: SPEECH_REPORT }));
});
test.afterAll(async () => {
  await server?.close();
});

const DAYS = ['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z'];
const go = (page, hash) =>
  page.evaluate((to) => {
    location.hash = to;
  }, hash);
const start = (page) => page.getByRole('button', { name: 'Start', exact: true });
const stop = (page) => page.getByRole('button', { name: 'Stop', exact: true });

async function openPractice(page) {
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  await expect(start(page)).toBeEnabled();
}

test.describe('first visit', () => {
  test.use({ firstRun: true });

  test('1. choose a starting point and reach Practice', async ({ page, uncaught }) => {
    await page.goto(server.url);
    await page.getByRole('radio', { name: 'Feminine reference' }).click();
    for (const heading of [
      'How your band reads',
      'Your voice stays in this browser',
      'Where would you like to start?',
    ]) {
      await page.getByRole('button', { name: 'Continue', exact: true }).click();
      await expect(page.getByRole('heading', { level: 1, name: heading })).toBeFocused();
      expect(await sidewaysScroll(page)).toBe(0);
    }
    await page.getByRole('button', { name: 'Practice live' }).click();
    await expect(start(page).first()).toBeEnabled();
    await page.reload();
    await go(page, '#settings');
    await expect(page.getByRole('radio', { name: 'Feminine reference' })).toHaveAttribute(
      'aria-checked',
      'true'
    );
    expect(uncaught).toEqual([]);
  });
});

test('2. practice with live pitch, stop, save and find the take in Recordings', async ({
  context,
  page,
  uncaught,
}) => {
  await speak(context, 200);
  await openPractice(page);
  await start(page).click();
  await expect(stop(page)).toBeVisible();
  // The voice is 200 Hz, so the gauge reads 200 Hz give or take its rounding.
  await expect(page.locator('#practice-view .va-gauge[data-metric="pitch"]')).toContainText(
    /(199|200|201)\s*Hz/
  );
  expect(await sidewaysScroll(page)).toBe(0);
  await stopAndSaveTake(page);
  await go(page, '#recordings');
  await expect(libraryRows(page)).toHaveCount(1);
  expect(uncaught).toEqual([]);
});

test('3. a blocked microphone names this browser and offers to add a recording', async ({
  page,
  browserName,
}) => {
  await page.addInitScript(() => {
    MediaDevices.prototype.getUserMedia = async () => {
      throw new DOMException('Permission denied', 'NotAllowedError');
    };
  });
  await page.goto(`${server.url}#practice`);
  await start(page).click();
  const name = { chromium: 'Chrome or Edge', firefox: 'Firefox', webkit: 'Safari' }[browserName];
  await expect(
    page.getByRole('heading', { name: `Allow the microphone in ${name}` })
  ).toBeVisible();
  await expect(page.getByRole('link', { name: 'Add a recording instead' })).toBeVisible();
  expect(await sidewaysScroll(page)).toBe(0);
});

test('4. a reload during a take offers the take again', async ({ context, page, uncaught }) => {
  await speak(context, 200);
  await openPractice(page);
  await start(page).click();
  await takeLogged(page);
  await page.reload();
  const offer = page.getByRole('region', { name: 'Unsaved recordings' });
  await expect(offer).toContainText('was recorded but not saved');
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    offer.getByRole('button', { name: 'Download' }).click(),
  ]);
  expect(download.suggestedFilename()).toBe('unsaved-take.wav');
  const wav = readFileSync(await download.path());
  expect(wav.subarray(0, 4).toString()).toBe('RIFF');
  // At least a second of sound at 8 kHz or more, and not silence.
  expect(wav.length).toBeGreaterThan(16_000);
  expect(wav.subarray(44).some((byte) => byte !== 0)).toBe(true);
  await offer.getByRole('button', { name: 'Save and analyze' }).click();
  await expect(page.getByText('The take was saved')).toBeVisible();
  expect(uncaught).toEqual([]);
});

for (const [kind, file] of [
  ['WAV', SPEECH_WAV],
  ['MP3', SPEECH_MP3],
]) {
  test(`5. add a recording (${kind}) and read its result`, async ({ page, uncaught }) => {
    await page.goto(server.url);
    await upload(page, file);
    await expect(
      page.locator('#studio-top .va-band-scale[data-metric="pitch"] .bs-value')
    ).toHaveText(/^\d+ Hz$/);
    expect((await storedAudio(page)).sha256).toBe(
      createHash('sha256').update(readFileSync(file)).digest('hex')
    );
    expect(await sidewaysScroll(page)).toBe(0);
    expect(uncaught).toEqual([]);
  });

  test(`6. play a saved recording (${kind})`, async ({ page, uncaught }) => {
    await page.goto(server.url);
    await upload(page, file);
    await expect(
      page.locator('#studio-top .va-band-scale[data-metric="pitch"] .bs-value')
    ).toHaveText(/^\d+ Hz$/);
    await expectPlayback(page);
    expect(uncaught).toEqual([]);
  });
}

test('7. compare two recordings', async ({ page, uncaught }) => {
  await restoreBackup(page, server.url, reportBackup(DAYS));
  await go(page, '#recordings/take-2/vs/take-3');
  await expect(page.locator('#studio-compare h1')).toHaveText(
    /^Compare Sep 10(?:, 2026)? and Sep 20(?:, 2026)?$/
  );
  await expect(page.locator('#studio-compare .va-compare__row[data-metric="pitch"]')).toContainText(
    /\d+\s*Hz/
  );
  expect(await sidewaysScroll(page)).toBe(0);
  expect(uncaught).toEqual([]);
});

test('8. see progress over time', async ({ page, uncaught }) => {
  await restoreBackup(page, server.url, reportBackup(DAYS));
  await go(page, '#progress');
  await expect(page).toHaveTitle('Progress | Vocal Analyzer');
  await expect(page.locator('#progress-view .va-trend-chart').first()).toBeVisible();
  await expect(page.locator('#progress-view')).toContainText('Hz');
  expect(await sidewaysScroll(page)).toBe(0);
  expect(uncaught).toEqual([]);
});

test('9. export a backup and restore it in a new profile', async ({
  browser,
  contextOptions,
  page,
  uncaught,
}) => {
  await page.goto(server.url);
  await upload(page, SPEECH_WAV);
  await expect(
    page.locator('#studio-top .va-band-scale[data-metric="pitch"] .bs-value')
  ).toHaveText(/^\d+ Hz$/);
  const saved = await storedAudio(page);
  await go(page, '#settings');
  await openSettingsSection(page, 'Storage and backup');
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Export backup' }).click(),
  ]);
  const backup = test.info().outputPath('voice.vab');
  await download.saveAs(backup);
  // WebKit can share stored files between profiles at one origin, so the second has its own.
  const second = await site({ dir: process.env.E2E_RELEASE_DIR });
  const fresh = await browser.newContext(contextOptions);
  await fresh.addInitScript(skipFirstRun);
  try {
    const other = await fresh.newPage();
    await restoreBackup(other, second.url, backup);
    await go(other, '#recordings');
    await expect(libraryRows(other)).toHaveCount(1);
    expect(await storedAudio(other)).toEqual(saved);
  } finally {
    await fresh.close();
    await second.close();
  }
  expect(uncaught).toEqual([]);
});

test('10. open the app and practice with no connection', async ({ context, page, uncaught }) => {
  await speak(context, 200);
  const own = await site({ dir: process.env.E2E_RELEASE_DIR });
  try {
    await openInstalledApplication(page, own.url);
    await chooseFeminineReference(page);
  } finally {
    // `setOffline` does not reach Chromium's service worker; a stopped server does.
    await own.close();
  }
  await page.reload();
  await go(page, '#practice');
  await expect(start(page)).toBeEnabled();
  await start(page).click();
  await stopAndSaveTake(page);
  expect(uncaught).toEqual([]);
});
