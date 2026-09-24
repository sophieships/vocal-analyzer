// Practice on phones (#678): the live gauge is on the first screen while idle and while a take
// runs, one button starts and stops the take, and the exercise picker folds away while it runs.
// The running take uses a release whose fixture runtime has the stand-in Pyodide loader
// (release-fixture.mjs) and a fake microphone.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from './browsers.mjs';
import { assembleRelease, site } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 375, height: 667 } });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

// See layout.spec.mjs: Playwright's WebKit cannot open the application store.
async function skipWithoutFileSystem(page) {
  await page.goto(server.url);
  const works = await page.evaluate(() => navigator.storage?.getDirectory?.().then(() => true, () => false) ?? false);
  test.skip(!works, 'navigator.storage.getDirectory() fails in this browser build');
}

// The first gauge ring lies wholly inside the viewport and the page has not scrolled.
async function expectGaugeOnFirstScreen(page) {
  const ring = page.locator('#practice-view .practice-ring').first();
  await expect(ring).toBeVisible();
  const box = await ring.boundingBox();
  const { scrollY, innerHeight } = await page.evaluate(() => ({ scrollY: window.scrollY, innerHeight: window.innerHeight }));
  expect(scrollY).toBe(0);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.y + box.height).toBeLessThanOrEqual(innerHeight);
}

const transportButtons = page => page.getByRole('button', { name: /^(Start|Stop)$/ });

test('idle, the gauge is on the first screen beside one Start button', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.goto(`${server.url}#practice`);
  await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
  await expect(transportButtons(page)).toHaveCount(1);
  await expect(page.getByRole('combobox', { name: 'Exercise' })).toBeVisible();
  await expectGaugeOnFirstScreen(page);
  // The Feedback label sits on the line of its own control, not at the end of the gauge picker's.
  const label = await page.locator('#practice-view').getByText('Feedback', { exact: true }).boundingBox();
  const guide = await page.getByRole('button', { name: 'Guide', exact: true }).boundingBox();
  expect(label.y).toBeGreaterThanOrEqual(guide.y);
  expect(label.y + label.height).toBeLessThanOrEqual(guide.y + guide.height);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
});

test('a running take keeps the gauge on the first screen, folds the exercise picker away and restores it on Stop', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  await page.goto(`${server.url}#practice`);
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await start.click();
  await expect(page.getByText('Listening…')).toBeVisible();
  const stop = page.getByRole('button', { name: 'Stop', exact: true });
  await expect(stop).toBeEnabled();
  await expect(transportButtons(page)).toHaveCount(1);
  await expect(page.getByRole('combobox', { name: 'Exercise' })).toBeHidden();
  await expectGaugeOnFirstScreen(page);

  // Blind mode still hides the trace during the take.
  const trace = page.locator('#practice-view section[data-block="trace"]');
  await page.getByRole('button', { name: 'Blind', exact: true }).click();
  await expect(trace).toBeHidden();
  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(trace).toBeVisible();

  // A take shorter than one second of audio is not kept. The stand-in runtime streams no packets,
  // so nothing on the page counts the seconds.
  await page.waitForTimeout(2000);
  await stop.click();
  await expect(page.getByText('Take recap')).toBeVisible();
  await expect(transportButtons(page)).toHaveCount(1);
  await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeDisabled();
  await expect(page.getByRole('combobox', { name: 'Exercise' })).toBeVisible();
});
