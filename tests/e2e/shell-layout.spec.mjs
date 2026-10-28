// The shell's layout, which depends on the compiled stylesheet that jsdom cannot apply: the sticky
// header and its phone states, the header's controls at tablet and desktop widths and with larger
// text, and the tab bar's circle. Runs against the assembled browser release (see README.md).
import { expect, test } from './fixtures.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN });

test('the header stays at the top of the viewport while the page scrolls', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 1280, height: 360 });
  await page.goto('/#home');
  await expect(page.locator('#home-view [data-block="recordings"]')).toBeVisible();
  await page.mouse.wheel(0, 400);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  const header = page.locator('body > header.va-header');
  expect(await header.evaluate(node => node.getBoundingClientRect().top)).toBe(0);
  expect((await header.boundingBox()).height).toBe(64);
  await expect(page.locator('body > nav.va-tabbar')).toBeHidden();
});

// At rest the phone header shows the wordmark and the theme toggle. When the page's heading
// scrolls under it, it collapses to 48 px on surface 1 with the page name, and the bars that
// dock under it follow. Settings is tall enough to scroll only once it has read the saved
// settings, which needs the origin private file system.
test('at phone width the header collapses to the page name once the heading scrolls under it', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 667 });
  await page.goto('/#settings');
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
  const header = page.locator('body > header.va-header');
  await expect(header).toHaveAttribute('data-state', 'rest');
  expect((await header.boundingBox()).height).toBe(56);
  await expect(header.getByRole('link', { name: 'Vocal Analyzer', exact: true })).toBeVisible();
  await expect(header.getByRole('link', { name: 'Settings' })).toBeHidden();
  await page.mouse.wheel(0, 600);
  await expect(header).toHaveAttribute('data-state', 'scrolled');
  expect((await header.boundingBox()).height).toBe(48);
  await expect(header.getByText('Settings', { exact: true })).toBeVisible();
  await expect(header.getByRole('link', { name: 'Vocal Analyzer', exact: true })).toBeHidden();
  const background = await header.evaluate(node => getComputedStyle(node).backgroundColor);
  const surface1 = await page.evaluate(() => {
    const probe = document.body.appendChild(document.createElement('i'));
    probe.style.background = 'var(--surface-1)';
    const color = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return color;
  });
  expect(background).toBe(surface1);
  expect(await header.evaluate(node => getComputedStyle(node).borderBottomWidth)).toBe('0px');
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await expect(header).toHaveAttribute('data-state', 'rest');
});

// The circle reads Practice off Practice and opens it ready: the microphone opens only from
// the page that shows the gauge, after Start.
test('the tab bar circle opens Practice from Home without starting the microphone', async ({ page }) => {
  await page.addInitScript(() => {
    window.e2eMicrophoneRequests = 0;
    const devices = navigator.mediaDevices;
    if (!devices) return;
    const request = devices.getUserMedia.bind(devices);
    devices.getUserMedia = (...args) => { window.e2eMicrophoneRequests += 1; return request(...args); };
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#home');
  await expect(page.locator('#home-view')).toBeVisible();
  const tabs = page.locator('body > nav.va-tabbar');
  await tabs.getByRole('button', { name: 'Practice', exact: true }).click();
  await expect(page).toHaveURL(/#practice$/);
  await expect(page.getByRole('button', { name: 'Start', exact: true }).first()).toBeEnabled();
  await expect(tabs.getByRole('button', { name: 'Start', exact: true })).toBeVisible();
  expect(await page.evaluate(() => window.e2eMicrophoneRequests)).toBe(0);
});

test('the page follows the text size set in the browser', async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'Only Chromium lets a test change the default text size');
  const devtools = await page.context().newCDPSession(page);
  await devtools.send('Page.setFontSizes', { fontSizes: { standard: 20 } });
  await page.goto('/#home');
  const home = page.locator('body > header.va-header nav').getByRole('link', { name: 'Home', exact: true });
  // The header's links are 1rem, up to 20 px.
  expect(await home.evaluate(link => parseFloat(getComputedStyle(link).fontSize))).toBeCloseTo(20);
});

// A larger text size widens the header's type; at tablet widths and 125% text every header
// control stays inside the window, and the current page is underlined.
test('at tablet width and 125% text the header shows every control without scrolling', async ({ page }) => {
  for (const width of [700, 768]) {
    await page.setViewportSize({ width, height: 740 });
    await page.goto('/#studio');
    await page.addStyleTag({ content: ':root { font-size: 125% !important; }' });
    const header = page.locator('body > header.va-header');
    expect(await header.locator('.va-header__inner').evaluate(node => node.scrollWidth - node.clientWidth), `${width} px`).toBe(0);
    const controls = [
      ...['Home', 'Studio', 'Practice'].map(name => [name, header.getByRole('link', { name, exact: true })]),
      ['theme toggle', header.getByRole('button', { name: /^Switch to (light|dark) theme$/ })],
      ['Settings', header.getByRole('link', { name: 'Settings', exact: true })],
    ];
    for (const [name, control] of controls) {
      const { x, width: controlWidth, height } = await control.boundingBox();
      expect(x + controlWidth, `${name} at ${width} px`).toBeLessThanOrEqual(width);
      expect(height, `${name} at ${width} px`).toBeGreaterThanOrEqual(44);
    }
  }
});

// The current page's link is underlined and marked for assistive technology; on Settings,
// which the gear opens, no link is current.
test('at desktop width the header underlines the current page and none on Settings', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const nav = page.locator('body > header.va-header nav');
  for (const [hash, name] of [['#home', 'Home'], ['#studio', 'Studio'], ['#practice', 'Practice'], ['#settings', null]]) {
    await page.goto(`/${hash}`);
    await expect(nav.locator('[aria-current="page"]'), hash).toHaveCount(name ? 1 : 0);
    if (!name) continue;
    const link = nav.getByRole('link', { name, exact: true });
    await expect(link).toHaveAttribute('aria-current', 'page');
    expect(await link.evaluate(node => getComputedStyle(node).textDecorationLine), hash).toBe('underline');
  }
});
