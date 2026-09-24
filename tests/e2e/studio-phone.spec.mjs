// Studio on phones is two pages (#677): the library, and the report of #analyze/<session-id>.
// Opening a saved report runs the runtime's report presentation, so these tests use a release
// whose fixture runtime has the stand-in Pyodide loader (release-fixture.mjs), and seed the
// library by importing a backup in Settings.
import { createHash } from 'node:crypto';
import { expect, test } from '@playwright/test';
import { assembleRelease, site } from './releases.mjs';

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

// See layout.spec.mjs: Playwright's WebKit cannot open the application store.
async function skipWithoutFileSystem(page) {
  await page.goto(server.url);
  const works = await page.evaluate(() => navigator.storage?.getDirectory?.().then(() => true, () => false) ?? false);
  test.skip(!works, 'navigator.storage.getDirectory() fails in this browser build');
}

// A browser backup (web/app/storage/interchange.ts) of `count` saved recordings without audio,
// newest first: take-01.wav is the newest.
function backupOf(count) {
  const sha256 = data => createHash('sha256').update(data).digest('hex');
  const result = {
    analysis: {
      audio_info: { duration_seconds: 3, sample_rate: 16000, num_channels: 1, file_path: 'take.wav' },
      pitch: { mean: 180, median: 180, min: 160, max: 200, std_dev: 10, range: 40, percentage_voiced: 1 },
      formants: {},
      harmonicity: { mean_hnr_db: null },
      spectral_tilt: null,
    },
    timeline: {
      duration: 3,
      pitch_contour: [[0, 170], [1, 240], [2, 320], [3, 185]],
      formant_tracks: [[0, 500, 1500, 2700], [1.5, 520, 1520, 2720], [3, 540, 1540, 2740]],
      intensity_contour: [],
      waveform_samples: [],
      waveform_sample_rate: 4000,
    },
  };
  const sessions = Array.from({ length: count }, (_, index) => {
    const n = String(index + 1).padStart(2, '0');
    return {
      session: {
        id: `seed-${n}`, label: null, filename: `take-${n}.wav`, has_audio: false, result,
        timestamp: new Date(Date.UTC(2026, 8, 1) - index * 3_600_000).toISOString(),
      },
      audioId: null,
      audioType: null,
      provenance: { settings: {}, config: {}, profile: {}, runtime: { id: 'seed', version: '1' }, models: [] },
    };
  });
  const body = JSON.stringify({
    format: 'vocal-analyzer-backup', version: 1, sessions,
    preferences: { schema_version: 2 }, settings: [], artifacts: [],
  });
  const envelope = Buffer.from(JSON.stringify({ body, sha256: sha256(body) }));
  const length = Buffer.alloc(4);
  length.writeUInt32BE(envelope.length);
  return { name: 'seed.vab', mimeType: 'application/octet-stream', buffer: Buffer.concat([Buffer.from('VABAK001'), length, envelope]) };
}

const LIBRARY_SIZE = 24;

async function seedLibrary(page) {
  await page.goto(`${server.url}#settings`);
  await page.getByLabel('Backup file').setInputFiles(backupOf(LIBRARY_SIZE));
  await expect(page.getByText(`Imported ${LIBRARY_SIZE} recordings.`, { exact: false })).toBeVisible();
}

const library = page => page.getByRole('complementary', { name: 'Recording library' });
const rowButton = (page, name) => library(page).getByRole('listitem').filter({ hasText: name }).getByRole('button', { name: new RegExp(`^${name.replace('.', '\\.')} `) });
const backButton = page => page.getByRole('button', { name: 'Close this recording — back to the library' });
const horizontalOverflow = page => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// The report page: no library, the report and Back on screen, the player bar docked under the
// rail and the status region while the report scrolls, and no sideways scrolling.
async function expectReportPage(page, name) {
  await expect(page.locator('#transport-title')).toHaveText(name);
  await expect(library(page)).toBeHidden();
  await expect(page.locator('#studio-top')).toBeVisible();
  await expect(backButton(page)).toBeInViewport({ ratio: 1 });
  expect(await horizontalOverflow(page)).toBe(0);
  await page.mouse.wheel(0, 600);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  const status = page.locator('#studio-status');
  await expect(page.locator('#status-text')).toHaveText(`${name} - loaded from history`);
  await expect.poll(async () => {
    const statusBox = await status.boundingBox();
    const barBox = await page.locator('#player-bar').boundingBox();
    return [Math.round(statusBox.y), Math.round(barBox.y - statusBox.y - statusBox.height)];
  }).toEqual([64, 0]);
  await expect(backButton(page)).toBeInViewport({ ratio: 1 });
}

for (const width of [375, 390]) {
  test.describe(`Studio at ${width} px`, () => {
    test.beforeEach(async ({ page }) => {
      await skipWithoutFileSystem(page);
      await page.setViewportSize({ width, height: 740 });
      await seedLibrary(page);
    });

    test('a row opens its report page, and Back returns to the library where it was, on the opened row', async ({ page }) => {
      await page.evaluate(() => { location.hash = '#analyze'; });
      await expect(library(page).getByRole('listitem')).toHaveCount(LIBRARY_SIZE);
      await expect(page.getByRole('button', { name: 'Upload audio file' })).toBeInViewport();
      expect(await horizontalOverflow(page)).toBe(0);

      for (const back of [() => backButton(page).click(), () => page.goBack()]) {
        const row = rowButton(page, 'take-18.wav');
        await row.scrollIntoViewIfNeeded();
        const libraryScroll = await page.evaluate(() => window.scrollY);
        expect(libraryScroll).toBeGreaterThan(0);
        await row.click();
        await expect(page).toHaveURL(/#analyze\/seed-18$/);
        await expectReportPage(page, 'take-18.wav');

        await back();
        await expect(page).toHaveURL(/#analyze$/);
        await expect(library(page)).toBeVisible();
        await expect(page.locator('#studio-top')).toBeHidden();
        await expect(row).toBeFocused();
        await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(libraryScroll);
        expect(await horizontalOverflow(page)).toBe(0);
      }
    });

    test('a deep link opens the report page, and Back goes to the library on its row', async ({ page }) => {
      await page.goto(`${server.url}#analyze/seed-05`);
      await page.reload();
      await expectReportPage(page, 'take-05.wav');
      await backButton(page).click();
      await expect(page).toHaveURL(/#analyze$/);
      await expect(rowButton(page, 'take-05.wav')).toBeFocused();
      await expect(rowButton(page, 'take-05.wav')).toBeInViewport();
    });
  });
}
