// The Practice live gauge on a 390 x 844 phone, in light and dark, at 100 and 200% text:
// the step text and the gauge's readout share the screen without clipping or overlap, Glance dims
// the gauge to 30% until it is hovered, and Blind swaps it for the Blind card while the step text
// stays on screen. The microphone is silent (playTone in browsers.mjs), so the readout shows its
// placeholder, idle and armed: the number waits for a voice, and the plot shows from Start.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import {
  assembleRelease,
  chooseFeminineReference,
  chooseTakeSetting,
  openTakeSettings,
  site,
} from './releases.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 390, height: 844 } });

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

const overlap = (a, b) =>
  Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
  Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

// The step text, the resonance gauge's readout and its plot, measured in the page.
const measure = (page) =>
  page.evaluate(() => {
    const gauge = document.querySelector('#practice-view .va-gauge[data-metric="resonance"]');
    const box = (node) => node?.getBoundingClientRect().toJSON() ?? null;
    const readout = gauge?.querySelector('.va-gauge__readout');
    return {
      prompt: box(document.querySelector('#practice-view .va-chain-prompt__text')),
      readout: box(readout),
      plot: box(gauge?.querySelector('.lg-plot')),
      clipped: !readout || readout.scrollWidth > readout.clientWidth,
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      bed: gauge?.querySelector('.lg-plot')
        ? getComputedStyle(gauge.querySelector('.lg-plot')).backgroundColor
        : null,
    };
  });

async function openChainStep(page, size, theme) {
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  await page.evaluate(
    ({ size, theme }) => {
      document.documentElement.style.fontSize = `${(size / 100) * 16}px`;
      document.documentElement.dataset.theme = theme;
    },
    { size, theme }
  );
  await chooseTakeSetting(page, 'Show', 'Resonance');
  await page
    .getByRole('combobox', { name: 'Exercise', exact: true })
    .selectOption('resonance-target');
  await page.getByRole('combobox', { name: 'Vowel', exact: true }).selectOption('oo');
  await page.evaluate(() => window.scrollTo(0, 0));
}

// At rest the gauge has no plot; armed, the readout sits above the plot.
async function expectReadoutTogether(page, theme, armed) {
  const m = await measure(page);
  expect(m.overflow).toBe(0);
  expect(m.clipped).toBe(false);
  expect(m.readout.height).toBeGreaterThan(0);
  expect(overlap(m.readout, m.prompt)).toBe(0);
  expect(m.plot.height > 0).toBe(armed);
  if (!armed) return;
  expect(m.readout.bottom).toBeLessThanOrEqual(m.plot.top);
  // Light draws the plot on a white bed; dark leaves it on the page.
  expect(m.bed).toBe(theme === 'light' ? 'rgb(255, 255, 255)' : 'rgba(0, 0, 0, 0)');
}

for (const size of [100, 200]) {
  for (const theme of ['light', 'dark']) {
    test(`the live gauge readout and the step share the phone at ${size}% in ${theme}, idle and running`, async ({
      page,
      browserName,
    }) => {
      test.skip(
        browserName === 'webkit',
        'Playwright WebKit cannot open the application store and package cache together'
      );
      await openChainStep(page, size, theme);
      await expectReadoutTogether(page, theme, false);

      await page.evaluate(() => window.scrollTo(0, 0));
      await page.getByRole('button', { name: 'Start', exact: true }).click();
      await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
      await page.evaluate(() => window.scrollTo(0, 0));
      await expectReadoutTogether(page, theme, true);
      await page.getByRole('button', { name: 'Stop', exact: true }).click();
    });
  }
}

test('a phone can calibrate a vowel during a take and keeps live readings hidden in Blind', async ({
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await openChainStep(page, 100, 'light');
  await page.getByRole('button', { name: 'Start', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
  const sheet = await openTakeSettings(page);
  const control = (name) => sheet.getByRole('button', { name, exact: true });
  await control('Calibrate vowel').click();
  await expect(control('Lock vowel baseline')).toBeEnabled();
  await control('Blind').click();
  await expect(sheet.getByText('Live resonance hidden in Blind mode.')).toBeVisible();
  await expect(control('Snapshot')).toBeDisabled();
  await expect(control('Lock vowel baseline')).toBeDisabled();
  await control('Close').click();
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
});

test('Glance dims the trace and marker to 30% but not the in-band zone until hovered, and Blind shows the Blind card with the step text kept', async ({
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  await openChainStep(page, 100, 'light');
  const zone = page.locator('#practice-view .gauge-zone');
  const filter = (selector) =>
    zone
      .locator(selector)
      .first()
      .evaluate((node) => getComputedStyle(node).filter);
  await chooseTakeSetting(page, 'Feedback', 'Glance');
  await expect.poll(() => filter('.lg-trace')).toBe('opacity(0.3) saturate(0.4)');
  expect(await filter('.lg-marker')).toBe('opacity(0.3) saturate(0.4)');
  expect(await filter('.lg-zone')).toBe('none');
  expect(await filter('.lg-plot')).toBe('none');
  expect(await zone.evaluate((node) => getComputedStyle(node).opacity)).toBe('1');
  // With a mouse, hovering the gauge peeks: the trace and the readout come back while the pointer
  // stays. Only a device that reports (hover: hover) peeks this way; headless Firefox on Linux
  // reports none. practice-landscape.spec.mjs covers the Space peek, which every device has.
  const readout = zone.locator('.va-gauge__readout');
  await expect(readout).toBeHidden();
  if (await page.evaluate(() => matchMedia('(hover: hover)').matches)) {
    await zone.locator('.lg-name').first().hover();
    await expect.poll(() => filter('.lg-trace')).toBe('none');
    await expect(readout).toBeVisible();
    await page.mouse.move(0, 0);
    await expect.poll(() => filter('.lg-trace')).toBe('opacity(0.3) saturate(0.4)');
  }
  await chooseTakeSetting(page, 'Feedback', 'Blind');
  await expect(zone).toBeHidden();
  await expect(page.locator('#practice-view .va-blind')).toBeVisible();
  await expect(page.locator('#practice-view .va-chain-prompt__text')).toBeVisible();
  await chooseTakeSetting(page, 'Feedback', 'Guide');
  await expect(zone).toBeVisible();
});
