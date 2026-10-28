// Layout behaviour that depends on the compiled stylesheet, which jsdom cannot apply: Practice's
// Glance and Blind displays and its aside's alignment, the sticky header and its phone states, the
// tab bar's circle, disabled ghost buttons, and keyboard access to Home's upload control.
// phone-layout.spec.mjs covers the phone layout of every route. Runs against the assembled browser
// release (see README.md).
import { expect, test } from './fixtures.mjs';
import { chooseFeminineReference } from './releases.mjs';
import { importBackup, reportBackup, silentWav, skipWithoutFileSystem } from './seed.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN });

async function openPractice(page) {
  await page.goto('/#practice');
  await chooseFeminineReference(page);
  await expect(page.locator('#practice-view main')).toBeVisible();
}

test('blind feedback swaps the gauge for the Blind card, glance hides the readout, and guide shows it again', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await openPractice(page);
  const gauge = page.locator('#practice-view .gauge-zone');
  const readout = page.locator('#practice-view .va-gauge__readout');
  const card = page.getByText('Just you and your ear.', { exact: true });
  const caption = page.getByText('Trust your ear. The gauge is here when you want it.', { exact: true });
  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(gauge).toBeVisible();
  await expect(readout).toBeVisible();
  await expect(card).toBeHidden();

  await page.getByRole('button', { name: 'Glance', exact: true }).click();
  await expect(readout).toBeHidden();
  await expect(caption).toBeVisible();

  await page.getByRole('button', { name: 'Blind', exact: true }).click();
  await expect(gauge).toBeHidden();
  await expect(card).toBeVisible();

  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(gauge).toBeVisible();
  await expect(readout).toBeVisible();
  await expect(card).toBeHidden();
});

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

// Runs in every engine, WebKit included: it needs no application store.
test('a disabled ghost button is drawn fainter than an enabled one', async ({ page }) => {
  await page.goto('/#studio');
  // With no recording open, Studio's Re-analyze is disabled; Home's Customize, which Studio
  // hides, is enabled. Both are ghost buttons.
  const reanalyze = page.getByRole('button', { name: 'Re-analyze', includeHidden: true });
  const customize = page.locator('#home-customize-btn');
  await expect(reanalyze).toBeDisabled();
  await expect(customize).toBeEnabled();
  const opacity = button => button.evaluate(node => Number(getComputedStyle(node).opacity));
  expect(await opacity(reanalyze)).toBeLessThan(await opacity(customize));
});

// The page's ghost buttons may all be hidden, so this one places its own pair on top of the page,
// styled only by the bundle, with the colour transition off so the hovered colour is final.
test('hovering a disabled ghost button leaves it unlit, while an enabled one lights up', async ({ page }) => {
  await page.goto('/#studio');
  await page.evaluate(() => {
    for (const [id, disabled, left] of [['ghost-enabled', false, '0'], ['ghost-disabled', true, '200px']]) {
      const button = document.createElement('button');
      button.className = 'btn-ghost';
      button.id = id;
      button.disabled = disabled;
      button.textContent = id;
      button.setAttribute('style', `position:fixed;top:0;left:${left};z-index:1000;transition:none`);
      document.body.appendChild(button);
    }
  });
  // The highlight changes the border and the background; reports which of the two changed.
  const lit = async id => {
    const button = page.locator(`#${id}`);
    const read = () => button.evaluate(node => {
      const { borderColor, backgroundColor } = getComputedStyle(node);
      return { borderColor, backgroundColor };
    });
    await page.mouse.move(600, 600);
    const resting = await read();
    await button.hover();
    const hovered = await read();
    return {
      border: hovered.borderColor !== resting.borderColor,
      background: hovered.backgroundColor !== resting.backgroundColor,
    };
  };
  expect(await lit('ghost-enabled')).toEqual({ border: true, background: true });
  expect(await lit('ghost-disabled')).toEqual({ border: false, background: false });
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

test('at phone width a running analysis shows its status and Cancel, and the header does not overflow', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto('/#studio');
  // Holding the runtime package's lock keeps the analysis waiting for its runtime. A route
  // cannot hold the download instead: Firefox does not route the service worker's requests.
  const { runtimeId } = await (await page.request.get('/release.json')).json();
  await page.evaluate(name => new Promise(granted => {
    void navigator.locks.request(name, () => { granted(); return new Promise(() => {}); });
  }), `vocal-package:${runtimeId}`);
  await page.locator('#file-input').setInputFiles(silentWav());
  await page.getByRole('button', { name: 'Download and analyze' }).click();
  const status = page.locator('#studio-notices .va-notice--progress');
  await expect(status.locator('.va-notice__caption')).toHaveText('Analyzing the recording…');
  const cancel = status.getByRole('button', { name: 'Cancel' });
  for (const control of [status, cancel]) {
    await expect(control).toBeInViewport({ ratio: 1 });
    const { x, width } = await control.boundingBox();
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + width).toBeLessThanOrEqual(375);
  }
  expect((await page.locator('body > header.va-header').boundingBox()).height).toBe(56);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
});

test('Tab reaches Add recordings on Home, which shows a focus ring and opens the picker on Enter', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.goto('/#home');
  const add = page.locator('#home-view').getByRole('button', { name: 'Add recordings' });
  const ring = () => add.evaluate(button => getComputedStyle(button).boxShadow);
  // A mouse click opens the picker without leaving a keyboard focus ring behind.
  const clicked = page.waitForEvent('filechooser');
  await add.click();
  await clicked;
  expect(await ring()).toBe('none');
  // Waiting for a file chooser turns on Chromium's interception of the picker. On a busy
  // machine a key press sent at the same moment can reach the page first, and the picker
  // then opens unintercepted and no event arrives. The wait starts before the focus steps,
  // whose round trips to the page complete after interception is on.
  const chooser = page.waitForEvent('filechooser');
  // Clicking the list's heading starts the Tab order there, and Add recordings comes next.
  await page.locator('#home-view').getByRole('heading', { name: 'Recordings and practice' }).click();
  await page.keyboard.press('Tab');
  await expect(add).toBeFocused();
  expect(await ring()).not.toBe('none');
  await page.keyboard.press('Enter');
  expect((await chooser).isMultiple()).toBe(true);
});

test('at phone width the Home trend chart labels are at least 11 px', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await importBackup(page, '/', reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z']));
  await page.evaluate(() => { location.hash = '#home'; });
  const chart = page.locator('#home-view .va-trend-chart');
  await expect(chart).toBeVisible();
  // The chart is redrawn at its rendered width after layout, so the size is polled.
  const smallestLabel = () => chart.evaluate(svg => Math.min(...[...svg.querySelectorAll('text')]
    .map(text => parseFloat(getComputedStyle(text).fontSize) * text.getScreenCTM().a)));
  await expect.poll(smallestLabel).toBeGreaterThanOrEqual(11);
  expect(await chart.locator('text').count()).toBeGreaterThan(0);
});

// At desktop width the aside beside the stage starts at the stage's top and is only as tall as its
// content, and it names the goal band apart from this exercise's target (#954, X04).
test('at desktop width the Practice aside is top-aligned and names the goal band beside the exercise target', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 1280, height: 800 });
  await openPractice(page);
  await page.getByRole('combobox', { name: 'Exercise', exact: true }).selectOption('chant');
  const aside = page.locator('#practice-view aside');
  const band = await page.locator('#practice-view .va-target-line__value').textContent();
  expect(band).toMatch(/^\d+–\d+ Hz$/);
  // A fresh profile has no recordings: Chant holds the default 180 Hz, ±95 cents is about 170–190 Hz.
  await expect(aside).toContainText(`Goal band${band}This exercise's target180 Hz ±95 cents · about 170–190 HzDefault anchor (180 Hz)`);
  const stage = await page.locator('#practice-view .va-practice__stage').boundingBox();
  const box = await aside.boundingBox();
  expect(Math.abs(box.y - stage.y)).toBeLessThanOrEqual(1);
  expect(box.height).toBeLessThan(stage.height - 1);
});

// The "Today's session" pill carries the plan's title. At phone width with 200% text it wraps
// inside the viewport; at desktop width it stays one line inside the exercise picker (#971).
test("the Today's session pill wraps at phone width and 200% text and stays one line on a desktop", async ({ page }) => {
  await skipWithoutFileSystem(page);
  // A fresh profile has no recordings, so Practice offers the catalog's feminine plan.
  const pill = page.getByRole('button', { name: /^Today's session is ready: ?Lift & steady$/ });
  const title = pill.getByText('Lift & steady', { exact: true });
  const bar = page.locator('#practice-view .va-exercise-picker');

  await page.setViewportSize({ width: 375, height: 667 });
  await openPractice(page);
  await expect(pill).toBeVisible();
  await page.addStyleTag({ content: ':root { font-size: 200% !important; }' });
  for (const [name, node] of [['pill', pill], ['title', title]]) {
    const { x, width } = await node.boundingBox();
    expect(x, name).toBeGreaterThanOrEqual(0);
    expect(x + width, name).toBeLessThanOrEqual(375);
  }
  expect(await bar.evaluate(node => node.scrollWidth - node.clientWidth)).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0);

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.reload();
  await expect(pill).toBeVisible();
  const lineHeight = await pill.evaluate(node => parseFloat(getComputedStyle(node).lineHeight));
  const pillBox = await pill.boundingBox();
  const picker = await bar.boundingBox();
  // One line of text: the pill's content is no taller than its line height.
  expect(await pill.evaluate(node => {
    const style = getComputedStyle(node);
    return node.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
  })).toBeLessThanOrEqual(lineHeight + 1);
  // Inside the picker's card.
  expect(pillBox.x).toBeGreaterThanOrEqual(picker.x);
  expect(pillBox.x + pillBox.width).toBeLessThanOrEqual(picker.x + picker.width);
});
