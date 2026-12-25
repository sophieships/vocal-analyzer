// Practice on phones: the live gauge is on the first screen while idle and while a take
// runs, one button starts and stops the take, and the exercise picker folds away while it runs.
// The running take hears a microphone that plays a steady 200 Hz tone (playTone in browsers.mjs).
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import {
  assembleRelease,
  chooseChipOption,
  chooseFeminineReference,
  openTakeSettings,
  site,
  takeLogged,
} from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 375, height: 667 } });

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

// The first live gauge lies wholly inside the viewport and the page has not scrolled.
async function expectGaugeOnFirstScreen(page) {
  const gauge = page.locator('#practice-view .va-gauge').first();
  await expect(gauge).toBeVisible();
  const box = await gauge.boundingBox();
  const { scrollY, innerHeight } = await page.evaluate(() => ({
    scrollY: window.scrollY,
    innerHeight: window.innerHeight,
  }));
  expect(scrollY).toBe(0);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.y + box.height).toBeLessThanOrEqual(innerHeight);
}

const transportButtons = (page) => page.getByRole('button', { name: /^(Start|Stop)$/ });

test('idle, the gauge is on the first screen beside one Start button', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
  await expect(transportButtons(page)).toHaveCount(1);
  await expect(page.getByRole('combobox', { name: 'Exercise' })).toBeVisible();
  await expectGaugeOnFirstScreen(page);
  // In Take settings the Feedback label sits directly above its own control.
  const sheet = await openTakeSettings(page);
  // The sheet grows upward when the microphone's level joins it, which can be between the two measurements.
  await expect(async () => {
    const label = await sheet.getByText('Feedback', { exact: true }).boundingBox();
    const guide = await sheet.getByRole('button', { name: 'Guide', exact: true }).boundingBox();
    expect(label.y + label.height).toBeLessThanOrEqual(guide.y);
    expect(guide.y - (label.y + label.height)).toBeLessThan(16);
  }).toPass({ timeout: 5000 });
  await sheet.getByRole('button', { name: 'Close', exact: true }).click();
  await expect(sheet).toBeHidden();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  expect(overflow).toBe(0);
});

test('a running take keeps the gauge on the first screen, folds the exercise picker away and restores it on Stop', async ({
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await start.click();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
  const stop = page.getByRole('button', { name: 'Stop', exact: true });
  await expect(stop).toBeEnabled();
  await expect(transportButtons(page)).toHaveCount(1);
  await expect(page.getByRole('combobox', { name: 'Exercise' })).toBeHidden();
  await expectGaugeOnFirstScreen(page);

  // The header's feedback chip switches to Blind mid-take, which swaps the gauge for the Blind
  // card, and back to Guide.
  const gauge = page.locator('#practice-view .gauge-zone');
  await chooseChipOption(page, 'Feedback', 'Blind');
  await expect(gauge).toBeHidden();
  await expect(page.getByText('Just you and your ear.', { exact: true })).toBeVisible();
  await chooseChipOption(page, 'Feedback', 'Guide');
  await expect(gauge).toBeVisible();

  // A take shorter than one second of audio is not kept.
  await takeLogged(page);
  await stop.click();
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  // The transport holds only the recap's action bar, and the exercise picker waits for the next take.
  await expect(transportButtons(page)).toHaveCount(0);
  const actions = page.getByRole('group', { name: 'The finished take' });
  await expect(actions.getByRole('button')).toHaveText(['Discard', 'Save and analyze']);
  await expect(page.getByRole('combobox', { name: 'Exercise' })).toBeHidden();
});

test('Tab moves through Practice in the order the controls appear on screen', async ({
  browserName,
  page,
}) => {
  // WebKit on macOS follows Safari: Tab skips buttons and Option-Tab reaches them.
  const tab = browserName === 'webkit' && process.platform === 'darwin' ? 'Alt+Tab' : 'Tab';
  await page.goto(`${server.url}#practice`);
  const exercise = page.getByRole('combobox', { name: 'Exercise' });
  await expect(exercise).toBeVisible();
  await exercise.focus();
  // Each control Tab reaches in the Practice view, until focus leaves it.
  const reached = [];
  for (let press = 0; press < 60; press += 1) {
    const inView = await page.evaluate(() => {
      const control = document.activeElement;
      if (!control.closest('#practice-view')) return false;
      control.dataset.tabStop = String(document.querySelectorAll('[data-tab-stop]').length);
      return true;
    });
    if (!inView) break;
    reached.push(
      await page.evaluate(
        () =>
          document.activeElement.getAttribute('aria-label') ??
          document.activeElement.textContent.trim()
      )
    );
    await page.keyboard.press(tab);
  }
  expect(reached).toEqual(expect.arrayContaining(['Explain pitch', 'Start', 'Take settings']));
  // Measured with the page at the top, where the sticky bar is where it scrolls from. Each control
  // is on the row of the one before it and to its right, or on a lower row.
  const outOfOrder = await page.evaluate(() => {
    window.scrollTo({ top: 0, behavior: 'instant' });
    const stops = [...document.querySelectorAll('[data-tab-stop]')]
      .sort((a, b) => Number(a.dataset.tabStop) - Number(b.dataset.tabStop))
      .map((node) => ({
        name: node.getAttribute('aria-label') ?? node.textContent.trim(),
        box: node.getBoundingClientRect(),
      }));
    const problems = [];
    for (let index = 1; index < stops.length; index += 1) {
      const [before, after] = [stops[index - 1], stops[index]];
      const sameRow = after.box.top < before.box.bottom && before.box.top < after.box.bottom;
      if (sameRow ? after.box.left < before.box.left : after.box.top < before.box.top)
        problems.push(`${after.name} after ${before.name}`);
    }
    return problems;
  });
  expect(outOfOrder).toEqual([]);
});

test('a control keeps focus when the window turns wider than a phone and back', async ({
  page,
}) => {
  await page.goto(`${server.url}#practice`);
  const settings = page.getByRole('button', { name: 'Take settings', exact: true });
  await settings.focus();
  await page.setViewportSize({ width: 844, height: 390 });
  await expect(settings).toBeFocused();
  await page.setViewportSize({ width: 375, height: 667 });
  await expect(settings).toBeFocused();
});
