// Layout behaviour that depends on the compiled stylesheet, which jsdom cannot apply: the
// Practice blind-mode veil, the footer on Practice, the sticky top rail, the rail at phone
// width and keyboard access to Home's upload control. Runs against the assembled browser
// release (see README.md).
import { expect, test } from '@playwright/test';
import { assembleRelease, site } from './releases.mjs';
import { importBackup, reportBackup, silentWav, skipWithoutFileSystem } from './seed.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN });

async function openPractice(page) {
  await page.goto('/#practice');
  await expect(page.locator('#practice-view main')).toBeVisible();
}

test('blind feedback hides the live trace and session scores, and guide shows them again', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await openPractice(page);
  const trace = page.locator('#practice-view section[data-block="trace"]');
  const scores = page.locator('#practice-view .session-cells');
  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(trace).toBeVisible();
  await expect(scores).toBeVisible();

  await page.getByRole('button', { name: 'Blind', exact: true }).click();
  await expect(trace).toBeHidden();
  await expect(scores).toBeHidden();

  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(trace).toBeVisible();
  await expect(scores).toBeVisible();
});

test('the footer is hidden on Practice and shown on Home', async ({ page }) => {
  const footer = page.locator('body > footer');
  await openPractice(page);
  await expect(footer).toBeHidden();
  await page.goto('/#home');
  await expect(page.locator('#home-view')).toBeVisible();
  await expect(footer).toBeVisible();
});

test('the top rail stays at the top of the viewport while the page scrolls', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 1280, height: 360 });
  await page.goto('/#home');
  await expect(page.locator('#home-view [data-block="recordings"]')).toBeVisible();
  await page.mouse.wheel(0, 400);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  const top = await page.locator('header.va-rail').evaluate(rail => rail.getBoundingClientRect().top);
  expect(top).toBe(0);
});

test('at phone width the rail fits one row without scrolling the page sideways', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto('/#home');
  await expect(page.locator('#home-view')).toBeVisible();
  const rail = page.locator('header.va-rail');
  const box = await rail.boundingBox();
  expect(box.height).toBe(64);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
  // Every rail control is inside the viewport.
  for (const control of await rail.locator('a, button').all()) {
    if (!(await control.isVisible())) continue;
    const { x, width } = await control.boundingBox();
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + width).toBeLessThanOrEqual(375);
  }
  // With the wordmark folded away, the mark and the icon-only Customize keep their names.
  await expect(page.getByRole('link', { name: 'Vocal Analyzer — Home' })).toBeVisible();
  await expect(rail.getByRole('button', { name: 'Customize' })).toBeVisible();
});

test('at phone width a running analysis shows its status and Cancel, and the rail does not overflow', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto('/#analyze');
  // Holding the runtime package's lock keeps the analysis waiting for its runtime. A route
  // cannot hold the download instead: Firefox does not route the service worker's requests.
  const { runtimeId } = await (await page.request.get('/release.json')).json();
  await page.evaluate(name => new Promise(granted => {
    void navigator.locks.request(name, () => { granted(); return new Promise(() => {}); });
  }), `vocal-package:${runtimeId}`);
  await page.locator('#file-input').setInputFiles(silentWav());
  const status = page.locator('#status-text');
  await expect(status).toHaveText('Analyzing the recording…');
  const cancel = page.getByRole('button', { name: 'Cancel analysis' });
  for (const control of [status, cancel]) {
    await expect(control).toBeInViewport({ ratio: 1 });
    const { x, width } = await control.boundingBox();
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + width).toBeLessThanOrEqual(375);
  }
  expect((await page.locator('header.va-rail').boundingBox()).height).toBe(64);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
});

test('Tab reaches the Home upload control, which shows a focus ring and opens the picker on Enter', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.goto('/#home');
  const upload = page.getByLabel('Upload recordings');
  const ring = () => upload.evaluate(input => getComputedStyle(input.closest('label')).outlineStyle);
  // A mouse click opens the picker without leaving a keyboard focus ring behind.
  const clicked = page.waitForEvent('filechooser');
  await page.getByText('Upload recordings').click();
  await clicked;
  expect(await ring()).toBe('none');
  // A fresh profile has no recordings, so the upload control is the first focusable
  // element after the hero heading.
  const heading = page.locator('#home-view [data-block="hero"] h1');
  await heading.click();
  await page.keyboard.press('Tab');
  await expect(upload).toBeFocused();
  expect(await ring()).not.toBe('none');
  const chooser = page.waitForEvent('filechooser');
  await page.keyboard.press('Enter');
  expect((await chooser).isMultiple()).toBe(true);
});

test.describe('a saved report at phone width', () => {
  // Opening a saved report runs the runtime's report presentation, which the stand-in Pyodide
  // loader of this release's fixture runtime answers (release-fixture.mjs).
  let server;
  test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
  test.afterAll(async () => { await server?.close(); });

  for (const width of [375, 390]) {
    test(`at ${width} px fits the viewport with every metric card inside it`, async ({ page }) => {
      await skipWithoutFileSystem(page);
      await page.setViewportSize({ width, height: 740 });
      await importBackup(page, server.url, reportBackup(['2026-09-22T00:00:00Z']));
      await page.evaluate(() => { location.hash = '#analyze'; });
      await page.getByRole('complementary', { name: 'Recording library' }).getByRole('button', { name: /^take-1\.wav / }).click();
      await expect(page.locator('#status-text')).toHaveText('take-1.wav - loaded from history');
      await expect(page.locator('#vowel-space-host svg')).toBeVisible();
      const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(await overflow()).toBe(0);
      // The metric cards sit in the closed "All metrics" disclosure; open it to measure them.
      await page.locator('#studio-all-metrics > summary').click();
      const cards = page.locator('#studio-bays .cell');
      await expect(cards.first()).toBeVisible();
      expect(await overflow()).toBe(0);
      const boxes = await cards.evaluateAll(cells => cells.map(cell => cell.getBoundingClientRect().toJSON()));
      expect(boxes.filter(box => box.width > 0).length).toBeGreaterThan(0);
      for (const { left, right } of boxes) {
        expect(left).toBeGreaterThanOrEqual(0);
        expect(right).toBeLessThanOrEqual(width);
      }
    });
  }
});

test('at phone width the Home trend chart labels are at least 11 px', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await importBackup(page, '/', reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z']));
  await page.evaluate(() => { location.hash = '#home'; });
  const chart = page.locator('#home-view svg[aria-label$="trend"]');
  await expect(chart).toBeVisible();
  // The chart is redrawn at its rendered width after layout, so the size is polled.
  const smallestLabel = () => chart.evaluate(svg => Math.min(...[...svg.querySelectorAll('text')]
    .map(text => parseFloat(getComputedStyle(text).fontSize) * text.getScreenCTM().a)));
  await expect.poll(smallestLabel).toBeGreaterThanOrEqual(11);
  expect(await chart.locator('text').count()).toBeGreaterThan(0);
});
