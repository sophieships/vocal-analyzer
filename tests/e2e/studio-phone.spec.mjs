// Studio on phones is two pages: the library at #recordings, and the report of
// #recordings/<session-id>. Opening a saved report runs the runtime's report presentation, so these
// tests use a release whose fixture runtime has the stand-in Pyodide loader
// (release-fixture.mjs), and seed the library by importing a backup in Settings. The library's
// own layout is checked at 375 x 667 and 390 x 844 at 100, 125 and 200 % text.
import { expect, test } from './fixtures.mjs';
import { expectBundledAnalysis, assembleRelease, site } from './releases.mjs';
import { hiddenUnderTabBar } from './phone-shell.mjs';
import { setTextSize } from './phone-page.mjs';
import { backupFile, restoreBackup, skipWithoutFileSystem } from './seed.mjs';

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease({ pyodide: true }));
});
test.afterAll(async () => {
  await server?.close();
});

// `count` saved recordings without audio, newest first: take-01.wav is the newest.
function libraryBackup(count) {
  const result = {
    analysis: {
      audio_info: {
        duration_seconds: 3,
        sample_rate: 16000,
        num_channels: 1,
        file_path: 'take.wav',
      },
      pitch: {
        mean: 180,
        median: 180,
        min: 160,
        max: 200,
        std_dev: 10,
        range: 40,
        percentage_voiced: 1,
      },
      formants: {},
      harmonicity: { mean_hnr_db: null },
      spectral_tilt: null,
    },
    timeline: {
      duration: 3,
      pitch_contour: [
        [0, 170],
        [1, 240],
        [2, 320],
        [3, 185],
      ],
      formant_tracks: [
        [0, 500, 1500, 2700],
        [1.5, 520, 1520, 2720],
        [3, 540, 1540, 2740],
      ],
      intensity_contour: [],
      waveform_samples: [],
      waveform_sample_rate: 4000,
    },
  };
  return backupFile(
    Array.from({ length: count }, (_, index) => {
      const n = String(index + 1).padStart(2, '0');
      return {
        id: `seed-${n}`,
        label: null,
        filename: `take-${n}.wav`,
        has_audio: false,
        result,
        timestamp: new Date(Date.UTC(2026, 8, 1) - index * 3_600_000).toISOString(),
      };
    })
  );
}

const LIBRARY_SIZE = 24;

const seedLibrary = (page) => restoreBackup(page, server.url, libraryBackup(LIBRARY_SIZE));

const library = (page) => page.getByRole('region', { name: 'Recordings' });
const rowButton = (page, name) =>
  library(page)
    .getByRole('listitem')
    .filter({ hasText: name })
    .getByRole('button', { name: new RegExp(`^${name.replace('.', '\\.')} `) });
const header = (page) => page.locator('body > header.va-header');
const headerBack = (page) => header(page).getByRole('button', { name: 'Back to Recordings' });
const horizontalOverflow = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// The report page: no library, the report and Back on screen, the 44 px play bar docked on
// the tab bar, and no sideways scrolling. The phone header is in its Back state, 56 px:
// "‹ Recordings" and the recording's name, with no other action; its Back is the one way back to
// the library. Re-analyze sits at the end of the page, not in the head or the strip. Scrolled to
// the end, the reading clears the strip and the tab bar: the page's bottom padding is the two
// together.
async function expectReportPage(page, name) {
  await expect(page.locator('#reading-name')).toHaveText(name);
  await expect(library(page)).toBeHidden();
  await expect(page.locator('#studio-top')).toBeVisible();
  await expect(header(page)).toHaveAttribute('data-state', 'back');
  await expect(headerBack(page)).toBeVisible();
  await expect(header(page).locator('.va-header__title')).toHaveText('');
  await expect(header(page).locator('.va-header__actions button')).toHaveCount(0);
  await expect(
    page.getByRole('button', { name: 'Close this recording — back to the library' })
  ).toHaveCount(0);
  await expect(page.locator('#reanalyze-btn')).toBeHidden();
  await expect(
    page.locator('#studio-end').getByRole('button', { name: 'Re-analyze' })
  ).toBeAttached();
  await expect(page.locator('#studio-top .va-reading__title')).toContainText(name);
  expect(await horizontalOverflow(page)).toBe(0);
  const strip = page.getByRole('region', { name: 'Player' });
  await expect(strip.getByRole('button', { name: 'Play', exact: true })).toBeInViewport({
    ratio: 1,
  });
  const tabBar = await page.locator('.va-tabbar').boundingBox();
  const stripBox = await strip.boundingBox();
  expect([
    Math.round(stripBox.height),
    Math.round(tabBar.y - stripBox.y - stripBox.height),
  ]).toEqual([44, 0]);
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await expect
    .poll(() =>
      page.evaluate(() => {
        const padding = (element) => parseFloat(getComputedStyle(element).paddingBottom);
        const end = document.getElementById('studio-end').getBoundingClientRect().bottom;
        const stripTop = document.querySelector('.va-player').getBoundingClientRect().top;
        return [
          padding(document.body) + padding(document.getElementById('dashboard-main')),
          end <= stripTop,
        ];
      })
    )
    .toEqual([84 + 44, true]);
  await expect(header(page)).toHaveAttribute('data-state', 'back');
  await expect(headerBack(page)).toBeInViewport({ ratio: 1 });
}

for (const width of [375, 390]) {
  test.describe(`Studio at ${width} px`, () => {
    test.beforeEach(async ({ page }) => {
      await skipWithoutFileSystem(page, server.url);
      await page.setViewportSize({ width, height: 740 });
      await seedLibrary(page);
    });

    test('a row opens its report page, and Back returns to the library where it was, on the opened row', async ({
      page,
    }) => {
      await page.evaluate(() => {
        location.hash = '#recordings';
      });
      await expect(library(page).getByRole('listitem')).toHaveCount(LIBRARY_SIZE);
      await expect(page.getByRole('button', { name: 'Add recording' })).toBeInViewport();
      expect(await horizontalOverflow(page)).toBe(0);

      for (const back of [() => headerBack(page).click(), () => page.goBack()]) {
        const row = rowButton(page, 'take-18');
        // Playwright can scroll again as it clicks. Back must restore the position at the press.
        await row.evaluate((button) => {
          button.scrollIntoView({ block: 'center', behavior: 'instant' });
          window.libraryScroll = null;
          button.addEventListener('pointerdown', () => (window.libraryScroll = window.scrollY), {
            once: true,
          });
        });
        await row.click();
        const libraryScroll = await page.evaluate(() => window.libraryScroll);
        expect(libraryScroll).toBeGreaterThan(0);
        await expect(page).toHaveURL(/#recordings\/seed-18$/);
        await expectBundledAnalysis(page, headerBack(page));
        // The opened row is gone with the library, so the focus moves to Back.
        await expect(headerBack(page)).toBeFocused();
        await expectReportPage(page, 'take-18');

        await back();
        await expect(page).toHaveURL(/#recordings$/);
        await expect(library(page)).toBeVisible();
        await expect(page.locator('#studio-top')).toBeHidden();
        await expect(header(page)).not.toHaveAttribute('data-state', 'back');
        await expect(row).toBeFocused();
        await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(libraryScroll);
        expect(await horizontalOverflow(page)).toBe(0);
      }
    });

    test('a deep link opens the report page, and Back goes to the library on its row', async ({
      page,
    }) => {
      await page.goto(`${server.url}#recordings/seed-05`);
      await page.reload();
      await expectBundledAnalysis(page, headerBack(page));
      await expectReportPage(page, 'take-05');
      await headerBack(page).click();
      await expect(page).toHaveURL(/#recordings$/);
      await expect(rowButton(page, 'take-05')).toBeFocused();
      await expect(rowButton(page, 'take-05')).toBeInViewport();
    });
  });
}

// Library controls whose hit area is under 44 x 44 px. A control's hit area is its box, or its
// ::after when that is larger (the design system's dense buttons, links and segments widen
// their target with an inset ::after).
const smallLibraryControls = (page) =>
  page.evaluate(() => {
    const problems = [];
    for (const control of document.querySelectorAll('#studio-library :is(a, button, input)')) {
      if (!control.checkVisibility({ visibilityProperty: true })) continue;
      const box = control.getBoundingClientRect();
      const after = getComputedStyle(control, '::after');
      const extra = after.content !== 'none' && after.position === 'absolute';
      const width = Math.max(box.width, extra ? parseFloat(after.width) || 0 : 0);
      const height = Math.max(box.height, extra ? parseFloat(after.height) || 0 : 0);
      if (width < 43.5 || height < 43.5) {
        const name =
          control.getAttribute('aria-label') ||
          control.textContent.trim() ||
          control.getAttribute('placeholder');
        problems.push(`${name} is ${Math.round(width)} x ${Math.round(height)} px`);
      }
    }
    return problems;
  });

for (const [width, height] of [
  [375, 667],
  [390, 844],
]) {
  test.describe(`the Studio library at ${width} x ${height}`, () => {
    test.beforeEach(async ({ page }) => {
      await skipWithoutFileSystem(page, server.url);
      await page.setViewportSize({ width, height });
      await seedLibrary(page);
    });

    test('at 100, 125 and 200 % text it does not scroll sideways, its controls are 44 x 44 px, and the tab bar leaves the last row clear', async ({
      page,
    }) => {
      await page.evaluate(() => {
        location.hash = '#recordings';
      });
      await expect(library(page).getByRole('listitem')).toHaveCount(LIBRARY_SIZE);
      // An older month's heading, named by the month alone, is on screen once the groups render.
      await expect(
        library(page).locator('.va-week__heading').filter({ hasNotText: /week/ }).first()
      ).toBeVisible();
      const problems = [];
      for (const textSize of [100, 125, 200]) {
        if (textSize !== 100) await setTextSize(page, textSize);
        await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
        const overflow = await horizontalOverflow(page);
        if (overflow) problems.push(`${textSize}% text: the page scrolls ${overflow} px sideways`);
        for (const problem of await smallLibraryControls(page))
          problems.push(`${textSize}% text: ${problem}`);
        for (const problem of await hiddenUnderTabBar(page))
          problems.push(`${textSize}% text: ${problem}`);
        const lastRow = await page.evaluate(() => {
          const rows = document.querySelectorAll('#studio-library .va-row');
          const bar = document.querySelector('body > nav.va-tabbar').getBoundingClientRect();
          return Math.round(rows[rows.length - 1].getBoundingClientRect().bottom - bar.top);
        });
        if (lastRow > 0)
          problems.push(`${textSize}% text: the tab bar covers the last row by ${lastRow} px`);
      }
      expect(problems).toEqual([]);
    });

    test('search narrows the rows by name, and Clear brings them back', async ({ page }) => {
      await page.evaluate(() => {
        location.hash = '#recordings';
      });
      await expect(library(page).getByRole('listitem')).toHaveCount(LIBRARY_SIZE);
      const search = library(page).getByRole('searchbox', { name: 'Search recordings' });
      await search.fill('take-0');
      await expect(library(page).getByRole('listitem')).toHaveCount(9);
      await search.fill('no such take');
      await expect(library(page).getByText('No recordings match “no such take”.')).toBeVisible();
      await library(page).getByRole('button', { name: 'Clear' }).click();
      await expect(library(page).getByRole('listitem')).toHaveCount(LIBRARY_SIZE);
      expect(await horizontalOverflow(page)).toBe(0);
    });
  });
}
