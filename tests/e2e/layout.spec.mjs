// Layout behaviour that depends on the compiled stylesheet, which jsdom cannot apply: the
// Practice blind-mode veil, the footer on Practice, the sticky top rail and the rail at phone
// width. Runs against the assembled browser release (see README.md).
import { expect, test } from '@playwright/test';

test.use({ baseURL: process.env.E2E_ORIGIN });

// The browser application opens its recording store in the origin private file system when it
// starts. Playwright's WebKit rejects navigator.storage.getDirectory() with UnknownError on
// macOS and has no navigator.storage on Linux, so Home stays on "Preferences unavailable" and a
// Practice feedback-mode change is reverted. Tests that need a started application skip where
// the origin private file system is unavailable.
async function skipWithoutFileSystem(page) {
  await page.goto('/');
  const works = await page.evaluate(() => navigator.storage?.getDirectory?.().then(() => true, () => false) ?? false);
  test.skip(!works, 'navigator.storage.getDirectory() fails in this browser build');
}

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
