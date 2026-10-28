// Layout behaviour that depends on the compiled stylesheet, which jsdom cannot apply: Practice's
// Glance and Blind displays, disabled ghost buttons, keyboard access to Home's upload control,
// Home's deltas at each width, and the phone folds of Home and the Studio reading.
// shell-layout.spec.mjs covers the header and the tab bar, and phone-layout.spec.mjs the phone
// layout of every route. Runs against the assembled browser release (see README.md).
import { expect, test } from './fixtures.mjs';
import { assembleRelease, chooseFeminineReference, site } from './releases.mjs';
import { homeFoldProblems, openFoldHome, openFoldReading, readingFoldProblems, showHomeReferences, showReadingReferences, thirdScaleRevealProblems } from './phone-fold.mjs';
import { hiddenUnderTabBar } from './phone-shell.mjs';
import { importBackup, reportBackup, silentWav, skipWithoutFileSystem } from './seed.mjs';

// The phone folds are set on a 390 x 844 iPhone 13 Pro (HOME.md and STUDIO.md, "Fold target"),
// here as its CSS viewport in the installed app, under the 47 px status bar, and in a Safari tab
// with the toolbar shown. Both heights are the 18 Oct design review's estimates; #1085's iOS
// Simulator measurement replaces them with the innerHeight it measures.
const INSTALLED = { width: 390, height: 797 };
const SAFARI = { width: 390, height: 664 };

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

// Safari's page zoom at 125 % scales every CSS length and lays the page out 312 CSS px wide. A root
// zoom does both in every engine; a 1.25 device scale factor would leave the layout as at 100 %.
const ZOOM_125 = ':root { zoom: 1.25 }';

// The phone folds (#1085): at the top of Home and of a Studio reading, what must show above the tab
// bar, or above the player docked on it. The release's fixture runtime presents a saved report
// unchanged and answers the exercise library with the catalog's, so Home has its Next row.
// Some fits below still overrun (measured in Chromium); each such case is marked failing with its
// overrun until the layout fits or the measured viewports change. Home's overruns include the
// 16 px that the empty Done row under the header takes until #1170 hides it.
test.describe('the phone folds', () => {
  let server;
  test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true, exercises: true })); });
  test.afterAll(async () => { await server?.close(); });

  // Home's reference ranges start off (HOME.md); with them on, the provenance caption gains the
  // honesty line.
  for (const [name, viewport, zoom, references, overrun] of [
    ['installed at 100 % with reference ranges off', INSTALLED, false, false, null],
    ['installed at 100 % with reference ranges on', INSTALLED, false, true, "The Next row's Start button ends 10 px under the tab bar"],
    ['installed at 125 % zoom with reference ranges off', INSTALLED, true, false, "The Next row's Start button ends 217 px under the tab bar"],
    ['in Safari at 100 % with reference ranges off', SAFARI, false, false, "The Next row's Start button ends 102 px under the tab bar"],
  ]) {
    test(`Home ${name}: the three standings and the Next row's Start button end above the tab bar without scrolling`, async ({ page }) => {
      test.fail(overrun !== null, overrun);
      await openFoldHome(page, server.url, viewport);
      await showHomeReferences(page, references);
      if (zoom) await page.addStyleTag({ content: ZOOM_125 });
      expect(await homeFoldProblems(page)).toEqual([]);
    });
  }

  // The seeded recordings share one report, so every metric is steady.
  test('Home shows its deltas once at each width: one line under the standings on a phone, a delta under each standing on a wider screen', async ({ page }) => {
    await openFoldHome(page, server.url, INSTALLED);
    const line = page.locator('#home-view').getByText('Since last time: pitch, resonance and expressiveness steady.', { exact: true });
    const each = page.locator('#home-view').getByText('steady since last time', { exact: true });
    await expect(line).toBeVisible();
    await expect(each).toHaveCount(3);
    await expect(each.filter({ visible: true })).toHaveCount(0);
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect(line).toBeHidden();
    await expect(each.filter({ visible: true })).toHaveCount(3);
  });

  test('Home in Safari at 125 % zoom scrolls, and scrolled to the end its last row ends above the tab bar', async ({ page }) => {
    await openFoldHome(page, server.url, SAFARI);
    await page.addStyleTag({ content: ZOOM_125 });
    expect(await hiddenUnderTabBar(page)).toEqual([]);
    expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  });

  test('the Studio reading installed at 100 % with reference ranges off: the headline, the provenance and the three hero scales end above the docked player', async ({ page }) => {
    test.fail(true, 'On main the third hero scale ends 99 px under the player');
    await openFoldReading(page, server.url, INSTALLED);
    await showReadingReferences(page, false);
    expect(await readingFoldProblems(page)).toEqual([]);
  });

  for (const [name, viewport, zoom, references] of [['installed at 125 % zoom', INSTALLED, true, false], ['in Safari at 100 %', SAFARI, false, false], ['installed at 100 % with reference ranges on', INSTALLED, false, true]]) {
    test(`the Studio reading ${name} scrolls to reveal the third hero scale, and its bottom scroll padding is the player and the tab bar`, async ({ page }) => {
      await openFoldReading(page, server.url, viewport);
      await showReadingReferences(page, references);
      if (zoom) await page.addStyleTag({ content: ZOOM_125 });
      expect(await thirdScaleRevealProblems(page)).toEqual([]);
    });
  }
});
