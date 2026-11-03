// Practice while a take runs, on the fixture runtime's stand-in Pyodide loader (release-fixture.mjs)
// and a fake microphone: six seconds of voiced 200 Hz chunks at -18 dBFS, then silence. The Transport
// takes the tab bar's place, the readout is 128 px on a desktop and 96 px on a phone, Space on the
// page starts a take and Esc stops it.
// The pill changes once its state has held for 150 ms between paints. A busy host can hand the
// worker's first second of chunks to the page in one burst, so the voice lasts well past it.
// The fixture sends no packets after its voice, so silence mid-take is covered by the jsdom flow
// cases (tests/web_golden/practice_flow_take_figures_cases.mjs).
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseFeminineReference, site, startPracticeTake } from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone() });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true, voiced: 60 })); });
test.afterAll(async () => { await server?.close(); });

const transport = page => page.locator('#practice-view .va-transport');
const pitch = page => page.locator('#practice-view .va-gauge[data-metric="pitch"]');
const fontSize = locator => locator.evaluate(node => getComputedStyle(node).fontSize);

test('on a desktop the transport records with the input level, the readout is 128 px, and Esc stops', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 1280, height: 900 });
  await startPracticeTake(page);
  await expect(transport(page).getByText('Recording', { exact: true })).toBeVisible();
  await expect(transport(page).getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
  await expect(pitch(page).locator('.lg-value')).toHaveText('200');
  expect(await fontSize(pitch(page).locator('.lg-value'))).toBe('128px');
  // Live, the pitch number needs no name row, and the pill shares the number's line. The pill
  // follows the number by the 150 ms hold (PRACTICE.md decision 3).
  await expect(pitch(page).locator('.lg-name')).toBeHidden();
  await expect(pitch(page).locator('.va-status-pill')).toHaveText('inside your band');
  const [value, pill] = await Promise.all(['.lg-value', '.va-status-pill'].map(part => pitch(page).locator(part).boundingBox()));
  expect(pill.x).toBeGreaterThan(value.x + value.width);
  // -18 dBFS sits 22 dB above the meter's -40 dBFS floor of a 40 dB span.
  await expect(transport(page).locator('.va-transport__fill')).toHaveAttribute('style', 'width: 55%;');
  // The fixture's voice repaints the clock while it lasts; the jsdom flow cases time it.
  await expect(transport(page).locator('.va-transport__time')).toHaveText(/^0:0\d$/);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  await expect(transport(page)).not.toHaveAttribute('data-running');
});

test('on a phone the transport replaces the tab bar and the header shows the running exercise', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 390, height: 844 });
  await startPracticeTake(page);
  const tabs = page.locator('body > nav.va-tabbar');
  await expect(transport(page).getByText('Recording', { exact: true })).toBeVisible();
  await expect(tabs).toBeHidden();
  const stop = transport(page).getByRole('button', { name: 'Stop', exact: true });
  const box = await stop.boundingBox();
  expect([box.width, box.height]).toEqual([72, 72]);
  const bar = await transport(page).boundingBox();
  expect(bar.y + bar.height).toBe(844);
  const header = page.locator('body > header.va-header');
  await expect(header).toHaveAttribute('data-state', 'running');
  await expect(header.locator('.va-practice__running-exercise')).toHaveText('Free practice');
  await expect(header.getByRole('button', { name: 'Feedback: Guide', exact: true })).toBeVisible();
  await expect(pitch(page).locator('.lg-value')).toHaveText('200');
  expect(await fontSize(pitch(page).locator('.lg-value'))).toBe('96px');
  // On a phone the pill sits under the number.
  await expect(pitch(page).locator('.lg-name')).toBeHidden();
  await expect(pitch(page).locator('.va-status-pill')).toHaveText('inside your band');
  const [value, pill] = await Promise.all(['.lg-value', '.va-status-pill'].map(part => pitch(page).locator(part).boundingBox()));
  expect(pill.y).toBeGreaterThanOrEqual(value.y + value.height);
  // The hollow median ring keeps out of the band's edge numbers at the plot's right whatever the
  // median, so it never shares a column with them.
  const ring = pitch(page).locator('.lg-center');
  await expect(ring).toBeVisible();
  const ringBox = await ring.boundingBox();
  for (const edge of await pitch(page).locator('.lg-edge').all()) {
    const edgeBox = await edge.boundingBox();
    expect(ringBox.x + ringBox.width).toBeLessThanOrEqual(edgeBox.x);
  }
  await stop.click();
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
});

test('Space pressed on the page, with no control focused, starts a take and Esc stops it', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 1280, height: 900 });
  await chooseFeminineReference(page);
  await page.evaluate(() => { location.hash = '#practice'; });
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  const focusOnPage = async () => {
    await page.evaluate(() => { if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); });
    expect(await page.evaluate(() => document.activeElement === document.body)).toBe(true);
  };
  // On a device without the analyzer, Space asks first like Start; after the download Practice is
  // Ready again, so the take starts on the next Space.
  await focusOnPage();
  await page.keyboard.press(' ');
  expect(await agreeToRuntimeDownload(page, transport(page).getByText('Recording', { exact: true }))).toBe(true);
  await expect(transport(page)).not.toHaveAttribute('data-running');
  await expect(start).toBeEnabled();
  await focusOnPage();
  await page.keyboard.press(' ');
  await expect(transport(page).getByText('Recording', { exact: true })).toBeVisible();
  await expect(transport(page)).toHaveAttribute('data-running');
  // A take stopped before Practice hears its voice ends as No voice was heard, with no recap.
  await expect(pitch(page).locator('.lg-value')).toHaveText('200');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  await expect(transport(page)).not.toHaveAttribute('data-running');
});
