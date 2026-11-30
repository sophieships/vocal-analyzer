// The shell's layout, which depends on the compiled stylesheet that jsdom cannot apply: the sidebar
// at each width and while a take runs, the phone header and its states, the phone tab bar, and the
// page's response to the browser's text size. Runs against the assembled browser release (see
// README.md).
import { expect, test } from './fixtures.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN });

const sidebar = (page) => page.locator('body > aside.va-sidebar');
const bodyPaddingLeft = (page) =>
  page.evaluate(() => parseFloat(getComputedStyle(document.body).paddingLeft));
const PAGES = ['Practice', 'Recordings', 'Progress', 'Settings'];

// At 1280 px and wider the sidebar is 240 px tall as the viewport, with each page's label beside
// its icon; the body starts to its right, the phone header and tab bar are not drawn, and the
// current page's link is marked for assistive technology.
test('at desktop width the sidebar is 240 px with labels and marks the current page', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/#recordings');
  await expect(page.locator('#analyzer-view')).toBeVisible();
  const aside = sidebar(page);
  const box = await aside.boundingBox();
  expect(box.x).toBe(0);
  expect(box.width).toBe(240);
  expect(box.height).toBe(800);
  expect(await bodyPaddingLeft(page)).toBe(240);
  await expect(page.locator('body > header.va-header')).toBeHidden();
  await expect(page.locator('body > nav.va-tabbar')).toBeHidden();
  for (const name of PAGES) {
    const link = aside.getByRole('link', { name, exact: true });
    await expect(link).toBeVisible();
    expect(
      (await link.locator('.va-sidebar__label').boundingBox()).width,
      `${name} label`
    ).toBeGreaterThan(40);
  }
  await expect(aside.locator('[aria-current="page"]')).toHaveCount(1);
  await expect(aside.getByRole('link', { name: 'Recordings', exact: true })).toHaveAttribute(
    'aria-current',
    'page'
  );
  await expect(aside.getByRole('link', { name: 'Help', exact: true })).toHaveAttribute(
    'href',
    '/docs/'
  );
  await page.goto('/#settings');
  await expect(aside.getByRole('link', { name: 'Settings', exact: true })).toHaveAttribute(
    'aria-current',
    'page'
  );
  await expect(aside.locator('[aria-current="page"]')).toHaveCount(1);
});

// Between 640 and 1279 px the sidebar collapses to 64 px: the icons stay, each item keeps its name
// for assistive technology, the labels are not drawn, and every control stays inside the sidebar
// at a finger's size.
test('at tablet width the sidebar collapses to its icons', async ({ page }) => {
  for (const width of [700, 1024]) {
    await page.setViewportSize({ width, height: 740 });
    await page.goto('/#practice');
    const aside = sidebar(page);
    expect((await aside.boundingBox()).width, `${width} px`).toBe(64);
    expect(await bodyPaddingLeft(page), `${width} px`).toBe(64);
    await expect(page.locator('body > header.va-header')).toBeHidden();
    await expect(page.locator('body > nav.va-tabbar')).toBeHidden();
    for (const name of [...PAGES, 'Help']) {
      const link = aside.getByRole('link', { name, exact: true });
      await expect(link).toBeVisible();
      const label = await link.locator('.va-sidebar__label').boundingBox();
      expect(label.width, `${name} label at ${width} px`).toBeLessThanOrEqual(1);
      const { x, width: linkWidth, height } = await link.boundingBox();
      expect(x + linkWidth, `${name} at ${width} px`).toBeLessThanOrEqual(64);
      expect(height, `${name} at ${width} px`).toBeGreaterThanOrEqual(44);
    }
    const theme = aside.getByRole('button', { name: /^Switch to (light|dark) theme$/ });
    const { x, width: themeWidth, height } = await theme.boundingBox();
    expect(x + themeWidth, `theme toggle at ${width} px`).toBeLessThanOrEqual(64);
    expect(height, `theme toggle at ${width} px`).toBeGreaterThanOrEqual(44);
  }
});

// While a take runs (html[data-take], set by Practice from Start until Stop) the sidebar collapses
// at every width, and expands again at Stop.
test('at desktop width the sidebar collapses while a take is in progress', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/#practice');
  const aside = sidebar(page);
  expect((await aside.boundingBox()).width).toBe(240);
  await page.evaluate(() => document.documentElement.setAttribute('data-take', ''));
  await expect.poll(async () => (await aside.boundingBox()).width).toBe(64);
  expect(await bodyPaddingLeft(page)).toBe(64);
  await page.evaluate(() => document.documentElement.removeAttribute('data-take'));
  await expect.poll(async () => (await aside.boundingBox()).width).toBe(240);
});

// At rest the phone header shows the wordmark and the theme toggle. When the page's heading
// scrolls under it, it collapses to 48 px on surface 1 with the page name, and the bars that
// dock under it follow. Settings is tall enough to scroll only once it has read the saved
// settings, which needs the origin private file system.
test('at phone width the header collapses to the page name once the heading scrolls under it', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 667 });
  await page.goto('/#settings');
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
  await expect(sidebar(page)).toBeHidden();
  const header = page.locator('body > header.va-header');
  await expect(header).toHaveAttribute('data-state', 'rest');
  expect(await header.evaluate((node) => node.getBoundingClientRect().top)).toBe(0);
  expect((await header.boundingBox()).height).toBe(56);
  await expect(header.getByRole('link', { name: 'Vocal Analyzer', exact: true })).toBeVisible();
  await expect(header.getByRole('link', { name: 'Settings' })).toBeHidden();
  await page.mouse.wheel(0, 600);
  await expect(header).toHaveAttribute('data-state', 'scrolled');
  expect((await header.boundingBox()).height).toBe(48);
  await expect(header.getByText('Settings', { exact: true })).toBeVisible();
  await expect(header.getByRole('link', { name: 'Vocal Analyzer', exact: true })).toBeHidden();
  const background = await header.evaluate((node) => getComputedStyle(node).backgroundColor);
  const surface1 = await page.evaluate(() => {
    const probe = document.body.appendChild(document.createElement('i'));
    probe.style.background = 'var(--surface-1)';
    const color = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return color;
  });
  expect(background).toBe(surface1);
  expect(await header.evaluate((node) => getComputedStyle(node).borderBottomWidth)).toBe('0px');
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await expect(header).toHaveAttribute('data-state', 'rest');
});

// The phone tab bar holds the four pages as links, each a finger's size and on the viewport's
// bottom edge, with the current page marked; the Practice tab opens Practice ready, and the
// microphone opens only from the page that shows the gauge, after Start.
test('at phone width the tab bar shows the four pages and opens Practice without starting the microphone', async ({
  page,
}) => {
  await page.addInitScript(() => {
    window.e2eMicrophoneRequests = 0;
    const devices = navigator.mediaDevices;
    if (!devices) return;
    const request = devices.getUserMedia.bind(devices);
    devices.getUserMedia = (...args) => {
      window.e2eMicrophoneRequests += 1;
      return request(...args);
    };
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#recordings');
  await expect(page.locator('#analyzer-view')).toBeVisible();
  const tabs = page.locator('body > nav.va-tabbar');
  await expect(tabs).toBeVisible();
  await expect(sidebar(page)).toBeHidden();
  await expect(tabs.getByRole('link')).toHaveText(PAGES);
  await expect(tabs.getByRole('button')).toHaveCount(0);
  await expect(tabs.locator('[aria-current="page"]')).toHaveText('Recordings');
  for (const name of PAGES) {
    const { width, height, y } = await tabs.getByRole('link', { name, exact: true }).boundingBox();
    expect(width, `${name} tab`).toBeGreaterThanOrEqual(44);
    expect(height, `${name} tab`).toBeGreaterThanOrEqual(44);
    expect(y + height, `${name} tab`).toBeLessThanOrEqual(844);
  }
  await tabs.getByRole('link', { name: 'Practice', exact: true }).click();
  await expect(page).toHaveURL(/#practice$/);
  await expect(tabs.locator('[aria-current="page"]')).toHaveText('Practice');
  await expect(page.getByRole('button', { name: 'Start', exact: true }).first()).toBeEnabled();
  expect(await page.evaluate(() => window.e2eMicrophoneRequests)).toBe(0);
});

test('the page follows the text size set in the browser', async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'Only Chromium lets a test change the default text size');
  const devtools = await page.context().newCDPSession(page);
  await devtools.send('Page.setFontSizes', { fontSizes: { standard: 20 } });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/#practice');
  const link = sidebar(page).getByRole('link', { name: 'Recordings', exact: true });
  // The sidebar's links are 1rem, up to 20 px.
  expect(await link.evaluate((node) => parseFloat(getComputedStyle(node).fontSize))).toBeCloseTo(
    20
  );
});
