// A long vowel-chain step on a 390 x 844 phone (#925): at 100, 125 and 200% text, in light and
// dark, idle and during a take, the step's text and the resonance gauge with its snapshot
// reference are on screen together, nothing clips or overlaps, focus shows, and the step is one
// live region. The running take uses the release's fixture runtime and a fake microphone.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseGoalIfAsked, site } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 390, height: 844 } });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

// Boxes of the step text, the ring and the snapshot caption, and the page's overflow.
const measure = page => page.evaluate(() => {
  const box = selector => document.querySelector(`#practice-view ${selector}`)?.getBoundingClientRect().toJSON() ?? null;
  const text = document.querySelector('#practice-view .chain-prompt-text');
  return {
    prompt: box('.chain-prompt-text'), ring: box('.practice-ring'), caption: box('.snapshot-caption'),
    clipped: text ? text.scrollWidth > text.clientWidth : true,
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    height: window.innerHeight,
    liveRegions: [...document.querySelectorAll('#practice-view [aria-live]')].filter(node => node.textContent.includes('Lou spoons')).length,
  };
});

const overlap = (a, b) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

async function expectTogether(page) {
  const m = await measure(page);
  expect(m.overflow).toBe(0);
  expect(m.clipped).toBe(false);
  expect(m.liveRegions).toBe(1);
  expect(overlap(m.prompt, m.ring)).toBe(0);
  expect(m.prompt.bottom).toBeLessThanOrEqual(m.ring.top);
  // The step text and the gauge's top half (its value and the snapshot tick) share the screen.
  expect(m.prompt.top).toBeGreaterThanOrEqual(0);
  expect(m.ring.top + m.ring.height / 2).toBeLessThanOrEqual(m.height);
}

async function openLongStep(page, size, theme) {
  await page.goto(`${server.url}#practice`);
  await chooseGoalIfAsked(page);
  await page.evaluate(({ size, theme }) => {
    document.documentElement.style.fontSize = `${size / 100 * 16}px`;
    document.documentElement.dataset.theme = theme;
  }, { size, theme });
  await page.getByRole('button', { name: 'Resonance', exact: true }).click();
  await page.getByRole('combobox', { name: 'Exercise', exact: true }).selectOption('resonance-target');
  await page.getByRole('button', { name: 'oo too', exact: true }).click();
  await page.getByRole('button', { name: 'Chain 2', exact: true }).click();
  for (let i = 0; i < 4; i++) await page.getByRole('button', { name: 'More complex', exact: true }).click();
  await expect(page.getByText('Lou spoons cool soup at noon, too', { exact: true })).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
}

for (const size of [100, 125, 200]) {
  for (const theme of ['light', 'dark']) {
    test(`the long step and the gauge share the phone screen at ${size}% in ${theme}, idle and running`, async ({ page, browserName }) => {
      test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
      await openLongStep(page, size, theme);
      await expectTogether(page);
      const less = page.getByRole('button', { name: 'Less complex', exact: true });
      await less.focus();
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Tab');
      await expect(less).toBeFocused();
      const outline = await less.evaluate(node => getComputedStyle(node).outlineStyle);
      expect(outline).not.toBe('none');

      await page.evaluate(() => window.scrollTo(0, 0));
      const start = page.getByRole('button', { name: 'Start', exact: true });
      await start.click();
      await agreeToRuntimeDownload(page, 'start', page.getByRole('button', { name: 'Stop', exact: true }));
      await expect(page.getByText('Listening…')).toBeVisible();
      await page.evaluate(() => window.scrollTo(0, 0));
      await expectTogether(page);
      await page.getByRole('button', { name: 'Stop', exact: true }).click();
    });
  }
}
