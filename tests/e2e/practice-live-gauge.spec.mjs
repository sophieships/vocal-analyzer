// The Practice live gauge (#933) on a 390 x 844 phone, in light and dark, at 100 and 200% text:
// the step text and the gauge's compact readout (number, unit and status pill) share the screen
// without clipping or overlap, the gauge's info control is reached by keyboard and shows its tip,
// Glance dims the gauge to 30%, and Blind swaps it for the Blind card while the step text stays
// on screen. The running take uses the release's fixture runtime and a fake microphone.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseFeminineReference, site } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 390, height: 844 } });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

const overlap = (a, b) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

// The step text, the resonance gauge's readout parts and its plot, measured in the page.
const measure = page => page.evaluate(() => {
  const gauge = document.querySelector('#practice-view .va-gauge[data-metric="resonance"]');
  const box = node => node?.getBoundingClientRect().toJSON() ?? null;
  const part = selector => gauge?.querySelector(selector);
  return {
    prompt: box(document.querySelector('#practice-view .chain-prompt-text')),
    value: box(part('.lg-value')), unit: box(part('.lg-unit')), pill: box(part('.va-status-pill')), plot: box(part('.lg-plot')),
    clipped: [part('.lg-value'), part('.va-status-pill')].some(node => !node || node.scrollWidth > node.clientWidth),
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    bed: part('.lg-plot') ? getComputedStyle(part('.lg-plot')).backgroundColor : null,
  };
});

async function openChainStep(page, size, theme) {
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  await page.evaluate(({ size, theme }) => {
    document.documentElement.style.fontSize = `${size / 100 * 16}px`;
    document.documentElement.dataset.theme = theme;
  }, { size, theme });
  await page.getByRole('button', { name: 'Resonance', exact: true }).click();
  await page.getByRole('combobox', { name: 'Exercise', exact: true }).selectOption('resonance-target');
  await page.getByRole('button', { name: 'oo too', exact: true }).click();
  await page.evaluate(() => window.scrollTo(0, 0));
}

async function expectReadoutTogether(page, theme) {
  const m = await measure(page);
  expect(m.overflow).toBe(0);
  expect(m.clipped).toBe(false);
  // The readout sits above the plot, and none of its parts covers another or the step text.
  for (const part of [m.value, m.unit, m.pill]) {
    expect(part.height).toBeGreaterThan(0);
    expect(part.bottom).toBeLessThanOrEqual(m.plot.top);
    expect(overlap(part, m.prompt)).toBe(0);
  }
  expect(overlap(m.value, m.pill)).toBe(0);
  expect(overlap(m.unit, m.pill)).toBe(0);
  // Light draws the plot on a white bed; dark leaves it on the page.
  expect(m.bed).toBe(theme === 'light' ? 'rgb(255, 255, 255)' : 'rgba(0, 0, 0, 0)');
}

for (const size of [100, 200]) {
  for (const theme of ['light', 'dark']) {
    test(`the live gauge readout and the step share the phone at ${size}% in ${theme}, idle and running`, async ({ page, browserName }) => {
      test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
      await openChainStep(page, size, theme);
      await expectReadoutTogether(page, theme);

      const info = page.getByRole('button', { name: 'About the Live resonance · dispersion gauge', exact: true });
      await info.focus();
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Tab');
      await expect(info).toBeFocused();
      await expect(page.locator('#gauge-tip-formant_dispersion')).toBeVisible();

      await page.evaluate(() => window.scrollTo(0, 0));
      await page.getByRole('button', { name: 'Start', exact: true }).click();
      await agreeToRuntimeDownload(page, 'start', page.getByRole('button', { name: 'Stop', exact: true }));
      await expect(page.getByText('Listening…')).toBeVisible();
      await page.evaluate(() => window.scrollTo(0, 0));
      await expectReadoutTogether(page, theme);
      await page.getByRole('button', { name: 'Stop', exact: true }).click();
    });
  }
}

test('Glance dims the trace and marker to 30% but not the in-band zone, and Blind shows the Blind card with the step text kept', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  await openChainStep(page, 100, 'light');
  const zone = page.locator('#practice-view .gauge-zone');
  const filter = selector => zone.locator(selector).first().evaluate(node => getComputedStyle(node).filter);
  await page.getByRole('button', { name: 'Glance', exact: true }).click();
  await expect.poll(() => filter('.lg-trace')).toBe('opacity(0.3) saturate(0.4)');
  expect(await filter('.lg-marker')).toBe('opacity(0.3) saturate(0.4)');
  expect(await filter('.lg-zone')).toBe('none');
  expect(await filter('.lg-plot')).toBe('none');
  expect(await zone.evaluate(node => getComputedStyle(node).opacity)).toBe('1');
  await page.getByRole('button', { name: 'Blind', exact: true }).click();
  await expect(zone).toBeHidden();
  await expect(page.locator('#practice-view .blind-card')).toBeVisible();
  await expect(page.locator('#practice-view .chain-prompt-text')).toBeVisible();
  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(zone).toBeVisible();
});
