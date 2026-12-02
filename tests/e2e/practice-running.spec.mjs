// Practice while a take runs, with the live analyzer hearing a microphone that plays a steady
// 200 Hz tone (playTone in browsers.mjs). The Transport takes the tab bar's place, the readout is
// 128 px on a desktop and 96 px on a phone, Space on the page starts a take and Esc stops it.
// The pill changes once its state has held for 150 ms between paints. Silence mid-take is covered
// by the jsdom flow cases (tests/web_golden/practice_flow_take_figures_cases.mjs).
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import {
  agreeToRuntimeDownload,
  assembleRelease,
  chooseFeminineReference,
  site,
  startPracticeTake,
  takeLogged,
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
  await playTone(context, [[200, 1]]);
});

const transport = (page) => page.locator('#practice-view .va-transport');
const pitch = (page) => page.locator('#practice-view .va-gauge[data-metric="pitch"]');
const fontSize = (locator) => locator.evaluate((node) => getComputedStyle(node).fontSize);

test('keyboard Start keeps focus, Space on Stop does not stop the take, and Enter hands focus to the recap', async ({
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await skipWithoutFileSystem(page, server.url);
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  const start = transport(page).getByRole('button', { name: 'Start', exact: true });
  const stop = transport(page).getByRole('button', { name: 'Stop', exact: true });
  await expect(start).toBeEnabled();
  await start.focus();
  await page.keyboard.press('Enter');
  await agreeToRuntimeDownload(page, stop, (agree) => agree.press('Enter'));
  await expect(stop).toBeEnabled();
  await expect(stop).toBeFocused();

  await takeLogged(page);
  await page.keyboard.press('Space');
  await expect(stop).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  await expect(transport(page).getByRole('button', { name: 'Save and analyze' })).toBeFocused();
});

test('on a desktop the transport records with the input level, the readout is 128 px, and Esc stops', async ({
  page,
}) => {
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
  const [value, pill] = await Promise.all(
    ['.lg-value', '.va-status-pill'].map((part) => pitch(page).locator(part).boundingBox())
  );
  expect(pill.x).toBeGreaterThan(value.x + value.width);
  // The tone is Web Audio's sawtooth at a gain of 0.15. The built-in wave is band-limited and scaled
  // to a peak of 1, so its Gibbs overshoot (1.179 times the ideal sawtooth's peak) is scaled away:
  // its RMS is 0.15 / (sqrt(3) * 1.179), -22.7 dBFS, 17.3 dB above the meter's -40 dBFS floor of a
  // 40 dB span, 43% of it. The level is measured per frame, so it is read within a point.
  const level = async () =>
    parseFloat(
      await transport(page)
        .locator('.va-transport__fill')
        .evaluate((fill) => fill.style.width)
    );
  await expect.poll(level).toBeGreaterThanOrEqual(42);
  expect(await level()).toBeLessThanOrEqual(44);
  // The clock runs while the voice sounds; the jsdom flow cases time it.
  await expect(transport(page).locator('.va-transport__time')).toHaveText(/^0:0\d$/);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  await expect(transport(page)).not.toHaveAttribute('data-running');
});

test('on a phone the transport replaces the tab bar and the header shows the running exercise', async ({
  page,
}) => {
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
  const [value, pill] = await Promise.all(
    ['.lg-value', '.va-status-pill'].map((part) => pitch(page).locator(part).boundingBox())
  );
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

test('Space pressed on the page, with no control focused, starts a take and Esc stops it', async ({
  page,
}) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 1280, height: 900 });
  await chooseFeminineReference(page);
  await page.evaluate(() => {
    location.hash = '#practice';
  });
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  const focusOnPage = async () => {
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    expect(await page.evaluate(() => document.activeElement === document.body)).toBe(true);
  };
  // On a device without the analyzer, Space asks first like Start; after the download the take
  // that Space asked for starts.
  await focusOnPage();
  await page.keyboard.press(' ');
  expect(
    await agreeToRuntimeDownload(page, transport(page).getByText('Recording', { exact: true }))
  ).toBe(true);
  await expect(transport(page).getByText('Recording', { exact: true })).toBeVisible();
  await expect(transport(page)).toHaveAttribute('data-running');
  // A take stopped before Practice hears its voice ends as No voice was heard, with no recap.
  await expect(pitch(page).locator('.lg-value')).toHaveText('200');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  await expect(transport(page)).not.toHaveAttribute('data-running');
});
