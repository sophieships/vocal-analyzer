// A long vowel-chain step on a 390 x 844 phone (#925): at 100, 125 and 200% text, in light and
// dark, idle and during a take, the step's text and a compact live resonance value are on screen
// together, nothing clips or overlaps, focus shows, and the step is one live region. At 200% the
// gauge falls below the fold under the practice bar and a long step, so the compact value is the
// step row's copy of the gauge's value. The microphone is silent (playTone in browsers.mjs), so the
// running take is armed.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import {
  assembleRelease,
  chooseFeminineReference,
  chooseTakeSetting,
  site,
  agreeToRuntimeDownload,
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

// Boxes of the step text, the live gauge and the step row's live value, and the page's overflow.
const measure = (page) =>
  page.evaluate(() => {
    const box = (selector) =>
      document.querySelector(`#practice-view ${selector}`)?.getBoundingClientRect().toJSON() ??
      null;
    const text = document.querySelector('#practice-view .va-chain-prompt__text');
    return {
      prompt: box('.va-chain-prompt__text'),
      gauge: box('.va-gauge'),
      live: box('.va-chain-prompt__live'),
      liveText: document.querySelector('#practice-view .va-chain-prompt__live')?.textContent ?? '',
      clipped: text ? text.scrollWidth > text.clientWidth : true,
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      height: window.innerHeight,
      liveRegions: [...document.querySelectorAll('#practice-view [aria-live]')].filter((node) =>
        node.textContent.includes('Lou spoons')
      ).length,
    };
  });

const overlap = (a, b) =>
  Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
  Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

async function expectTogether(page) {
  const m = await measure(page);
  expect(m.overflow).toBe(0);
  expect(m.clipped).toBe(false);
  expect(m.liveRegions).toBe(1);
  expect(overlap(m.prompt, m.gauge)).toBe(0);
  expect(m.prompt.bottom).toBeLessThanOrEqual(m.gauge.top);
  // The step text and the compact live value share the screen.
  expect(m.liveText).toMatch(/^resonance (—|\d+) Hz$/);
  expect(m.live.height).toBeGreaterThan(0);
  expect(m.live.top).toBeGreaterThanOrEqual(0);
  expect(m.prompt.top).toBeGreaterThanOrEqual(0);
  expect(Math.max(m.live.bottom, m.prompt.bottom)).toBeLessThanOrEqual(m.height);
  expect(overlap(m.live, m.prompt)).toBe(0);
}

async function openLongStep(page, size, theme) {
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
  await page.getByRole('button', { name: 'Chain 2', exact: true }).click();
  for (let i = 0; i < 4; i++)
    await page.getByRole('button', { name: 'More complex', exact: true }).click();
  await expect(page.getByText('Lou spoons cool soup at noon, too', { exact: true })).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
}

for (const size of [100, 125, 200]) {
  for (const theme of ['light', 'dark']) {
    test(`the long step and the gauge share the phone screen at ${size}% in ${theme}, idle and running`, async ({
      page,
      browserName,
    }) => {
      test.skip(
        browserName === 'webkit',
        'Playwright WebKit cannot open the application store and package cache together'
      );
      await openLongStep(page, size, theme);
      await expectTogether(page);
      const less = page.getByRole('button', { name: 'Less complex', exact: true });
      await less.focus();
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Tab');
      await expect(less).toBeFocused();
      // The focus ring is the button's box shadow.
      const ring = await less.evaluate((node) => getComputedStyle(node).boxShadow);
      expect(ring).not.toBe('none');

      await page.evaluate(() => window.scrollTo(0, 0));
      const start = page.getByRole('button', { name: 'Start', exact: true });
      await start.click();
      await agreeToRuntimeDownload(page, page.getByRole('button', { name: 'Stop', exact: true }));
      await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
      await page.evaluate(() => window.scrollTo(0, 0));
      await expectTogether(page);
      await page.getByRole('button', { name: 'Stop', exact: true }).click();
    });
  }
}
