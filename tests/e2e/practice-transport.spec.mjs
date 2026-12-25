// Practice's transport and Take settings on the 29 Oct 2026 frames (PRACTICE-SCREENS.md): the
// transport says each state at its left end, Settings opens Take settings, and a take started
// into silence waits with "Ready when you are". The microphone is silent (playTone in
// browsers.mjs), so the take stays armed.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import {
  assembleRelease,
  chooseFeminineReference,
  chooseTakeSetting,
  openTakeSettings,
  site,
} from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone() });

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease({ pyodide: true }));
});
test.afterAll(async () => {
  await server?.close();
});
test.beforeEach(async ({ context }) => {
  await playTone(context, [[0, 1]]);
});

const transport = (page) => page.locator('#practice-view .va-transport');
const title = (page) => transport(page).locator('.va-transport__title');
const caption = (page) => transport(page).locator('.va-transport__caption');

async function openPractice(page) {
  await skipWithoutFileSystem(page, server.url);
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
}

async function startIntoSilence(page) {
  await page.getByRole('button', { name: 'Start', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
}

test('on a desktop the transport reads Ready, Take settings holds the three sections, and a silent take waits', async ({
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await page.setViewportSize({ width: 1280, height: 800 });
  await openPractice(page);
  await expect(title(page)).toHaveText('Ready');
  await expect(caption(page)).toHaveText('Press Start or Space.');
  await expect(transport(page).locator('.va-transport__label')).toHaveText('Start');
  const safety = page.getByText('The app cannot hear strain. Stop if your voice hurts.');
  await expect(safety).toBeInViewport({ ratio: 1 });

  const sheet = await openTakeSettings(page);
  for (const group of ['Feedback', 'Show'])
    await expect(sheet.getByRole('group', { name: group })).toBeVisible();
  await expect(sheet.getByRole('combobox', { name: 'Microphone' })).toBeVisible();
  await expect(
    sheet.getByText(
      'Guide shows the number, your band and the trace while you speak. You can change this during a take.'
    )
  ).toBeVisible();
  await sheet.getByRole('button', { name: 'Close', exact: true }).click();
  await expect(sheet).toBeHidden();
  await chooseTakeSetting(page, 'Feedback', 'Glance');
  await expect(page.locator('#practice-view main')).toHaveAttribute('data-fb', 'glance');

  await startIntoSilence(page);
  await expect(title(page)).toHaveText('Ready when you are');
  await expect(caption(page)).toHaveText('The clock starts when you speak.');
  await expect(transport(page).locator('.va-transport__word')).toHaveText('Listening');
  await expect(safety).toBeHidden();
  // Armed, the gauge shows its empty plot with the band's edges and no reading.
  const pitch = page.locator('#practice-view .va-gauge[data-metric="pitch"]');
  await expect(pitch).toHaveAttribute('data-phase', 'armed');
  await expect(pitch.locator('.lg-plot')).toBeVisible();
  await expect(pitch.locator('.va-band-line__edit')).toBeHidden();
  // Settings stays on a desktop during the take; Show and Microphone wait for it to end.
  const during = await openTakeSettings(page);
  await expect(
    during
      .getByRole('group', { name: 'Feedback' })
      .getByRole('button', { name: 'Blind', exact: true })
  ).toBeEnabled();
  await expect(
    during.getByRole('group', { name: 'Show' }).getByRole('button', { name: 'Both', exact: true })
  ).toBeDisabled();
  await expect(during.getByRole('combobox', { name: 'Microphone' })).toBeDisabled();
  await during.getByRole('button', { name: 'Close', exact: true }).click();
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await expect(transport(page)).not.toHaveAttribute('data-running');
});

// At 1920 x 1080 Idle has the running layout: the page spans the width inside the 64 px
// inset, pitch two thirds and resonance one third, both plots drawn empty and level, running to
// the strain line at the foot of the window, with the band line at the end of pitch's name row.
test('at 1920 px Idle draws both plots empty, level and to the foot of the window', async ({
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await page.setViewportSize({ width: 1920, height: 1080 });
  await openPractice(page);
  await chooseTakeSetting(page, 'Show', 'Both');
  const gauge = (metric) => page.locator(`#practice-view .va-gauge[data-metric="${metric}"]`);
  await expect(gauge('pitch')).toHaveAttribute('data-phase', 'idle');
  await expect(gauge('pitch').locator('.lg-plot')).toBeVisible();
  await expect(gauge('pitch').locator('.va-status-pill')).toBeHidden();
  const plots = async () =>
    Promise.all(['pitch', 'resonance'].map((m) => gauge(m).locator('.lg-plot').boundingBox()));
  const [pitch, resonance] = await plots();
  const bar = await transport(page).boundingBox();
  expect(pitch.x).toBe(240 + 64);
  expect(resonance.x + resonance.width).toBeCloseTo(1920 - 64, 0);
  expect(pitch.width).toBeGreaterThan(resonance.width * 1.9);
  expect(resonance.y).toBeCloseTo(pitch.y, 0);
  expect(resonance.y + resonance.height).toBeCloseTo(pitch.y + pitch.height, 0);
  expect(pitch.height).toBeGreaterThan(450);
  // Only the strain line sits between the plots and the transport.
  const safety = await page.getByText('The app cannot hear strain.').boundingBox();
  expect(safety.y).toBeGreaterThan(pitch.y + pitch.height);
  expect(safety.y - (pitch.y + pitch.height)).toBeLessThan(60);
  expect(bar.y - (safety.y + safety.height)).toBeLessThan(60);
  // The transport ends at the window's foot (the browser build's license links sit under it).
  expect(bar.y + bar.height).toBeCloseTo(1080, 0);
  const [name, band] = await Promise.all([
    gauge('pitch').locator('.lg-name').boundingBox(),
    gauge('pitch').locator('.va-band-line').boundingBox(),
  ]);
  expect(band.y).toBeLessThan(name.y + name.height);
  expect(band.x + band.width).toBeCloseTo(pitch.x + pitch.width, 0);
  // Armed, the plots stay level and keep the window's height.
  await startIntoSilence(page);
  await expect(gauge('pitch')).toHaveAttribute('data-phase', 'armed');
  const [armedPitch, armedResonance] = await plots();
  expect(armedResonance.y).toBeCloseTo(armedPitch.y, 0);
  expect(armedPitch.height).toBeGreaterThan(450);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
});

// Pitch alone spans the page, so its band line follows the name instead of ending the row, and the
// placeholder keeps the frame's size.
test('at 1920 px with pitch alone the band line sits beside the name', async ({
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await page.setViewportSize({ width: 1920, height: 1080 });
  await openPractice(page);
  await chooseTakeSetting(page, 'Show', 'Pitch');
  const gauge = page.locator('#practice-view .va-gauge[data-metric="pitch"]');
  await expect(gauge).toHaveAttribute('data-phase', 'idle');
  const [name, band] = await Promise.all([
    gauge.locator('.lg-name').boundingBox(),
    gauge.locator('.va-band-line').boundingBox(),
  ]);
  expect(band.x).toBeGreaterThan(name.x + name.width);
  expect(band.x - (name.x + name.width)).toBeLessThan(64);
  expect(band.y).toBeLessThan(name.y + name.height);
});

test("at 1920 px Idle draws resonance's placeholder at 48 px with a 16 px unit", async ({
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await page.setViewportSize({ width: 1920, height: 1080 });
  await openPractice(page);
  await chooseTakeSetting(page, 'Show', 'Both');
  const resonance = page.locator('#practice-view .va-gauge[data-metric="resonance"]');
  await expect(resonance.locator('.lg-placeholder')).toHaveCSS('font-size', '48px');
  await expect(resonance.locator('.lg-unit')).toHaveCSS('font-size', '16px');
});

test('on a phone the transport sits on the first screen with Settings beside Start, and the docked bar says 0:00 while it waits', async ({
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await page.setViewportSize({ width: 390, height: 844 });
  await openPractice(page);
  await expect(title(page)).toHaveText('Ready');
  const start = await page.getByRole('button', { name: 'Start', exact: true }).boundingBox();
  const tabbar = await page.locator('.va-tabbar').boundingBox();
  expect(start.y + start.height).toBeLessThanOrEqual(tabbar.y);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  const settings = page.getByRole('button', { name: 'Take settings', exact: true });
  await expect(settings).toBeVisible();
  expect((await settings.boundingBox()).x).toBeGreaterThan(start.x + start.width);

  await startIntoSilence(page);
  await expect(title(page)).toHaveText('0:00');
  await expect(caption(page)).toHaveText('Ready when you are');
  await expect(settings).toBeHidden();
  await expect(page.locator('.va-tabbar')).toBeHidden();
  const stop = await page.getByRole('button', { name: 'Stop', exact: true }).boundingBox();
  expect(stop.y + stop.height).toBeLessThanOrEqual(844);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await expect(transport(page)).not.toHaveAttribute('data-running');
});
