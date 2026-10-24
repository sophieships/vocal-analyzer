// Layout behaviour that depends on the compiled stylesheet, which jsdom cannot apply: the
// Practice blind-mode veil, the footer on Practice, the sticky top rail, disabled ghost buttons,
// the rail at phone width, and keyboard access to Home's upload control. phone-layout.spec.mjs
// covers the phone layout of every route. Runs against the assembled browser release (see README.md).
import { expect, test } from '@playwright/test';
import { chooseGoalIfAsked } from './releases.mjs';
import { importBackup, reportBackup, silentWav, skipWithoutFileSystem } from './seed.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN });

async function openPractice(page) {
  await page.goto('/#practice');
  await chooseGoalIfAsked(page);
  await expect(page.locator('#practice-view main')).toBeVisible();
}

test('blind feedback hides the live trace and session scores, and guide shows them again', async ({ page }) => {
  // When a click's first attempt fails, for example while the Practice sections still slide in,
  // Playwright retries it after scrollIntoView, which the page's smooth scrolling animates. The
  // mouse events then land while the page moves, and in Firefox the mouseup and the click reach
  // the control's container instead of the button. Reduced motion stops both.
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await skipWithoutFileSystem(page);
  await openPractice(page);
  const trace = page.locator('#practice-view section[data-block="trace"]');
  const scores = page.locator('#practice-view .session-cells');
  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(trace).toBeVisible();
  await expect(scores).toBeVisible();

  await page.getByRole('button', { name: 'Blind', exact: true }).click();
  await expect(trace).toBeHidden();
  await expect(scores).toBeHidden();

  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(trace).toBeVisible();
  await expect(scores).toBeVisible();
});

test('the footer is hidden on Practice and shown on Home', async ({ page }) => {
  const footer = page.locator('body > footer');
  await openPractice(page);
  await expect(footer).toBeHidden();
  await page.goto('/#home');
  await expect(page.locator('#home-view')).toBeVisible();
  await expect(footer).toBeVisible();
});

test('the top rail stays at the top of the viewport while the page scrolls', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 1280, height: 360 });
  await page.goto('/#home');
  await expect(page.locator('#home-view [data-block="recordings"]')).toBeVisible();
  await page.mouse.wheel(0, 400);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  const top = await page.locator('header.va-rail').evaluate(rail => rail.getBoundingClientRect().top);
  expect(top).toBe(0);
});

// Runs in every engine, WebKit included: it needs no application store.
test('a disabled ghost button is drawn fainter than an enabled one', async ({ page }) => {
  await page.goto('/#analyze');
  // With no recording open, Studio's Re-analyze is disabled; the rail's Customize, which Studio
  // hides, is enabled. Both are ghost buttons.
  const reanalyze = page.getByRole('button', { name: 'Re-analyze', includeHidden: true });
  const customize = page.locator('header.va-rail').getByRole('button', { name: 'Customize', includeHidden: true });
  await expect(reanalyze).toBeDisabled();
  await expect(customize).toBeEnabled();
  const opacity = button => button.evaluate(node => Number(getComputedStyle(node).opacity));
  expect(await opacity(reanalyze)).toBeLessThan(await opacity(customize));
});

// The page's ghost buttons may all be hidden, so this one places its own pair on top of the page,
// styled only by the bundle, with the colour transition off so the hovered colour is final.
test('hovering a disabled ghost button leaves it unlit, while an enabled one lights up', async ({ page }) => {
  await page.goto('/#analyze');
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

test('at phone width the rail fits one row without scrolling the page sideways', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto('/#home');
  await expect(page.locator('#home-view')).toBeVisible();
  const rail = page.locator('header.va-rail');
  const box = await rail.boundingBox();
  expect(box.height).toBe(64);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
  // Every rail control is inside the viewport.
  for (const control of await rail.locator('a, button').all()) {
    if (!(await control.isVisible())) continue;
    const { x, width } = await control.boundingBox();
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + width).toBeLessThanOrEqual(375);
  }
  // With the wordmark and the mark folded away, the icon-only actions keep their names.
  await expect(rail.getByRole('button', { name: 'Customize' })).toBeVisible();
  await expect(rail.getByRole('link', { name: 'Help', exact: true })).toBeVisible();
});

test('the page follows the text size set in the browser', async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'Only Chromium lets a test change the default text size');
  const devtools = await page.context().newCDPSession(page);
  await devtools.send('Page.setFontSizes', { fontSizes: { standard: 20 } });
  await page.goto('/#home');
  const home = page.locator('header.va-rail nav').getByRole('link', { name: 'Home', exact: true });
  // The rail's links are 0.9rem.
  expect(await home.evaluate(link => parseFloat(getComputedStyle(link).fontSize))).toBeCloseTo(18);
});

// A larger text size widens the full rail, so it compacts at wider windows too (#721).
test('at tablet width and 125% text the rail shows every control without scrolling', async ({ page }) => {
  for (const width of [700, 768]) {
    await page.setViewportSize({ width, height: 740 });
    await page.goto('/#home');
    await page.addStyleTag({ content: ':root { font-size: 125% !important; }' });
    const rail = page.locator('header.va-rail');
    const inner = rail.locator('.va-rail-inner');
    expect(await inner.evaluate(node => node.scrollWidth - node.clientWidth), `${width} px`).toBe(0);
    const controls = [
      ['Customize', rail.getByRole('button', { name: 'Customize' })],
      ['Help', rail.getByRole('link', { name: 'Help', exact: true })],
      ['theme toggle', rail.getByRole('button', { name: 'Toggle light or dark theme' })],
    ];
    for (const [name, control] of controls) {
      const { x, width: controlWidth } = await control.boundingBox();
      expect(x + controlWidth, `${name} at ${width} px`).toBeLessThanOrEqual(width);
    }
  }
});

// At phone width the rail scrolls sideways, so it clips its content at its scrollport. The bar
// under the current route must be drawn inside it, or the route is not marked (#474).
test('at phone width the current route indicator is drawn inside the rail', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 });
  for (const [hash, name] of [['#home', 'Home'], ['#analyze', 'Studio'], ['#practice', 'Practice']]) for (const textSize of [100, 125]) {
    await page.goto(`/${hash}`);
    await page.addStyleTag({ content: `:root { font-size: ${textSize}% !important; }` });
    const link = page.locator('header.va-rail nav').getByRole('link', { name, exact: true });
    await expect(link).toHaveClass(/\bactive\b/);
    const { indicatorBottom, scrollportBottom } = await link.evaluate(anchor => {
      const scroller = anchor.closest('.va-rail-inner');
      const indicator = getComputedStyle(anchor, '::after');
      return {
        indicatorBottom: anchor.getBoundingClientRect().bottom - parseFloat(indicator.bottom),
        scrollportBottom: scroller.getBoundingClientRect().top + scroller.clientHeight,
      };
    });
    expect(indicatorBottom, `${name} at ${textSize}% text`).toBeLessThanOrEqual(scrollportBottom);
  }
});

test('at phone width a running analysis shows its status and Cancel, and the rail does not overflow', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto('/#analyze');
  // Holding the runtime package's lock keeps the analysis waiting for its runtime. A route
  // cannot hold the download instead: Firefox does not route the service worker's requests.
  const { runtimeId } = await (await page.request.get('/release.json')).json();
  await page.evaluate(name => new Promise(granted => {
    void navigator.locks.request(name, () => { granted(); return new Promise(() => {}); });
  }), `vocal-package:${runtimeId}`);
  await page.locator('#file-input').setInputFiles(silentWav());
  await page.getByRole('button', { name: 'Download and analyze' }).click();
  const status = page.locator('#status-text');
  await expect(status).toHaveText('Analyzing the recording…');
  const cancel = page.getByRole('button', { name: 'Cancel analysis' });
  for (const control of [status, cancel]) {
    await expect(control).toBeInViewport({ ratio: 1 });
    const { x, width } = await control.boundingBox();
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + width).toBeLessThanOrEqual(375);
  }
  expect((await page.locator('header.va-rail').boundingBox()).height).toBe(64);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
});

test('Tab reaches the Home upload control, which shows a focus ring and opens the picker on Enter', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.goto('/#home');
  const upload = page.getByLabel('Upload recordings');
  const ring = () => upload.evaluate(input => getComputedStyle(input.closest('label')).outlineStyle);
  // A mouse click opens the picker without leaving a keyboard focus ring behind.
  const clicked = page.waitForEvent('filechooser');
  await page.getByText('Upload recordings').click();
  await clicked;
  expect(await ring()).toBe('none');
  // Waiting for a file chooser turns on Chromium's interception of the picker. On a busy
  // machine a key press sent at the same moment can reach the page first, and the picker
  // then opens unintercepted and no event arrives. The wait starts before the focus steps,
  // whose round trips to the page complete after interception is on.
  const chooser = page.waitForEvent('filechooser');
  // A fresh profile has no recordings, so the upload control is the first focusable
  // element after the hero heading.
  const heading = page.locator('#home-view [data-block="hero"] h1');
  await heading.click();
  await page.keyboard.press('Tab');
  await expect(upload).toBeFocused();
  expect(await ring()).not.toBe('none');
  await page.keyboard.press('Enter');
  expect((await chooser).isMultiple()).toBe(true);
});

test('at phone width the Home trend chart labels are at least 11 px', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await importBackup(page, '/', reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z']));
  await page.evaluate(() => { location.hash = '#home'; });
  const chart = page.locator('#home-view svg[aria-label$="trend"]');
  await expect(chart).toBeVisible();
  // The chart is redrawn at its rendered width after layout, so the size is polled.
  const smallestLabel = () => chart.evaluate(svg => Math.min(...[...svg.querySelectorAll('text')]
    .map(text => parseFloat(getComputedStyle(text).fontSize) * text.getScreenCTM().a)));
  await expect.poll(smallestLabel).toBeGreaterThanOrEqual(11);
  expect(await chart.locator('text').count()).toBeGreaterThan(0);
});

// The "Today's session" pill carries the plan's title. At phone width with 200% text it wraps
// inside the viewport; at desktop width it stays one line in a one-row transport bar (#971).
test("the Today's session pill wraps at phone width and 200% text and stays one line on a desktop", async ({ page }) => {
  await skipWithoutFileSystem(page);
  // A fresh profile has no recordings, so Practice offers the catalog's feminine plan.
  const pill = page.getByRole('button', { name: "Today's session Lift & steady", exact: true });
  const title = pill.getByText('Lift & steady', { exact: true });
  const bar = page.locator('.practice-bar > div');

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
  const start = await page.getByRole('button', { name: 'Start', exact: true }).boundingBox();
  // One line of text: the pill's content is no taller than its line height.
  expect(await pill.evaluate(node => {
    const style = getComputedStyle(node);
    return node.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
  })).toBeLessThanOrEqual(lineHeight + 1);
  // One row: the pill and Start share a row.
  expect(Math.abs((pillBox.y + pillBox.height / 2) - (start.y + start.height / 2))).toBeLessThanOrEqual(2);
});
