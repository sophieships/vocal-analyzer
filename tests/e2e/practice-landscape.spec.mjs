// Practice's running view on a phone held sideways, and peek by keyboard in Glance (PRACTICE.md
// decisions 5, 7 and 9), on the fixture runtime's stand-in Pyodide loader and a fake microphone:
// ten voiced 200 Hz chunks, then silence, so the take keeps running after its voice.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import { assembleRelease, site, startPracticeTake } from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone() });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true, voiced: true })); });
test.afterAll(async () => { await server?.close(); });

const transport = page => page.locator('#practice-view .va-transport');
const pitch = page => page.locator('#practice-view .va-gauge[data-metric="pitch"]');

test('a phone held sideways shows the gauge and readout together beside a transport rail', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 844, height: 390 });
  await startPracticeTake(page);
  const stop = transport(page).getByRole('button', { name: 'Stop', exact: true });
  await expect(stop).toBeVisible();
  await expect(pitch(page).locator('.lg-value')).toHaveText('200');
  await expect(page.locator('body > header.va-header')).toBeHidden();
  await expect(pitch(page).locator('.lg-window')).toHaveText('last 12 s');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(844);
  // The rail runs the full height at the right edge with Stop at mid-height.
  const rail = await transport(page).boundingBox();
  expect([rail.x + rail.width, rail.y, rail.height]).toEqual([844, 0, 390]);
  const circle = await stop.boundingBox();
  expect(circle.width).toBeGreaterThanOrEqual(44);
  expect(circle.height).toBeGreaterThanOrEqual(44);
  expect(Math.round(circle.y + circle.height / 2)).toBe(195);
  // The readout and the whole plot sit on the first screen, left of the rail.
  const value = await pitch(page).locator('.lg-value').boundingBox();
  const plot = await pitch(page).locator('.lg-plot').boundingBox();
  expect(value.y).toBeGreaterThanOrEqual(0);
  expect(plot.y + plot.height).toBeLessThanOrEqual(390);
  expect(plot.x + plot.width).toBeLessThanOrEqual(rail.x);
  await stop.click();
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
});

test('in Glance, holding Space peeks at the number and releasing it hides it again', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(server.url + '#practice');
  await page.getByRole('button', { name: 'Glance', exact: true }).click();
  await startPracticeTake(page);
  const stop = transport(page).getByRole('button', { name: 'Stop', exact: true });
  await expect(stop).toBeVisible();
  await expect(page.getByRole('button', { name: 'Hold to peek', exact: true })).toBeVisible();
  // The runtime's consent sheet left the mouse over the gauge; away from it, hover does not peek.
  await page.mouse.move(1, 1);
  const readout = pitch(page).locator('.lg-value');
  await expect(readout).toBeHidden();
  await page.locator('body').focus();
  await page.keyboard.down('Space');
  await expect(readout).toHaveText('200');
  await expect(readout).toBeVisible();
  await page.keyboard.up('Space');
  await expect(readout).toBeHidden();
  await expect(stop).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
});
