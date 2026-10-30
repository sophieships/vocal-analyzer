// Layout behaviour that depends on the compiled stylesheet, which jsdom cannot apply: Practice's
// Glance and Blind displays and its aside's alignment, disabled ghost buttons, keyboard access to
// Home's upload control, Home's deltas at each width, and the phone folds of Home and the Studio
// reading. shell-layout.spec.mjs covers the header and the tab bar, and phone-layout.spec.mjs the
// phone layout of every route. Runs against the assembled browser release (see README.md).
import { expect, test } from './fixtures.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseFeminineReference, site } from './releases.mjs';
import { homeFoldProblems, openFoldHome, openFoldReading, readingFoldProblems, showHomeReferences, showReadingReferences, thirdScaleRevealProblems } from './phone-fold.mjs';
import { hiddenUnderTabBar } from './phone-shell.mjs';
import { importBackup, reportBackup, silentWav, skipWithoutFileSystem } from './seed.mjs';

// The phone folds are set on a 390 x 844 iPhone 13 Pro (HOME.md and STUDIO.md, "Fold target"). Each
// case is the CSS viewport #1085 measured in the iOS 26.1 Simulator, the same in all 3 loads. In
// the installed app the tab bar adds the 34 px home-indicator inset to its 84 px, which Playwright
// cannot apply, so that viewport is the measured innerHeight less 34 px. Page zoom at 125 % applies
// in the installed app as in Safari and divides the CSS viewport by 1.25 (390 / 1.25 = 312 px wide);
// Dynamic Type changes neither.
const INSTALLED = { width: 390, height: 763 }; // innerHeight 797, tab bar top 679
const INSTALLED_125 = { width: 312, height: 604 }; // innerHeight 638, tab bar top 520
const SAFARI = { width: 390, height: 699 }; // innerHeight 699, tab bar top 615
const SAFARI_125 = { width: 312, height: 559 }; // innerHeight 559, tab bar top 475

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
  // With no recording open, Studio's Re-analyze, a ghost button, is disabled; the enabled ghost
  // button is placed on the page, styled only by the bundle.
  const reanalyze = page.getByRole('button', { name: 'Re-analyze', includeHidden: true });
  await page.evaluate(() => {
    const button = document.createElement('button');
    button.className = 'btn-ghost';
    button.id = 'ghost-enabled';
    button.textContent = 'ghost-enabled';
    document.body.appendChild(button);
  });
  const enabled = page.locator('#ghost-enabled');
  await expect(reanalyze).toBeDisabled();
  await expect(enabled).toBeEnabled();
  const opacity = button => button.evaluate(node => Number(getComputedStyle(node).opacity));
  expect(await opacity(reanalyze)).toBeLessThan(await opacity(enabled));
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
  // The first recording downloads the runtime once the consent is agreed, and its analysis ends.
  await page.locator('#file-input').setInputFiles(silentWav());
  await agreeToRuntimeDownload(page, page.locator('#studio-notices .va-notice--progress'));
  await expect(page.locator('#studio-notices .va-notice--progress')).toHaveCount(0);
  // Holding the installed runtime package's lock then keeps the next analysis waiting for its
  // runtime. A route cannot hold the download instead: Firefox does not route the service
  // worker's requests.
  const { runtimeId } = await (await page.request.get('/release.json')).json();
  await page.evaluate(name => new Promise(granted => {
    void navigator.locks.request(name, () => { granted(); return new Promise(() => {}); });
  }), `vocal-package:${runtimeId}`);
  const second = silentWav();
  second.buffer[44] = 1;
  await page.locator('#file-input').setInputFiles({ ...second, name: 'take-2.wav' });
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

// The "Today's session" entry button carries the plan's title. At phone width with 200% text it
// wraps inside the viewport; at desktop width it stays one line inside the exercise picker (#971).
test("the Today's session entry wraps at phone width and 200% text and stays one line on a desktop", async ({ page }) => {
  await skipWithoutFileSystem(page);
  // A fresh profile has no recordings, so Practice offers the catalog's feminine plan.
  const pill = page.getByRole('button', { name: "Today's session is ready: Lift & steady", exact: true });
  const bar = page.locator('#practice-view .va-exercise-picker');

  await page.setViewportSize({ width: 375, height: 667 });
  await openPractice(page);
  await expect(pill).toBeVisible();
  await page.addStyleTag({ content: ':root { font-size: 200% !important; }' });
  const { x, width } = await pill.boundingBox();
  expect(x).toBeGreaterThanOrEqual(0);
  expect(x + width).toBeLessThanOrEqual(375);
  expect(await bar.evaluate(node => node.scrollWidth - node.clientWidth)).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0);

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.reload();
  await expect(pill).toBeVisible();
  const pillBox = await pill.boundingBox();
  const picker = await bar.boundingBox();
  // One line of text: the label lays out in a single line box.
  expect(await pill.evaluate(node => {
    const range = document.createRange();
    range.selectNodeContents(node.firstChild);
    return range.getClientRects().length;
  })).toBe(1);
  // Inside the picker's card.
  expect(pillBox.x).toBeGreaterThanOrEqual(picker.x);
  expect(pillBox.x + pillBox.width).toBeLessThanOrEqual(picker.x + picker.width);
});

// The phone folds (#1085): at the top of Home and of a Studio reading, what must show above the tab
// bar, or above the player docked on it. The release's fixture runtime presents a saved report
// unchanged and answers the exercise library with the catalog's, so Home has its Next row.
// Each fit below that overruns is marked failing with its overrun, measured in Chromium, until the
// layout fits.
test.describe('the phone folds', () => {
  let server;
  test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true, exercises: true })); });
  test.afterAll(async () => { await server?.close(); });

  // Home's reference ranges start off (HOME.md); with them on, the provenance caption gains the
  // honesty line.
  for (const [name, viewport, references, overrun] of [
    ['at 100 % with reference ranges off', INSTALLED, false, ''],
    ['at 100 % with reference ranges on', INSTALLED, true, "The Next row's Start button ends 28 px under the tab bar"],
    ['at 125 % zoom with reference ranges off', INSTALLED_125, false, "The Next row's Start button ends 191 px under the tab bar and standing 3 31 px"],
  ]) {
    test(`Home installed ${name}: the three standings and the Next row's Start button end above the tab bar without scrolling`, async ({ page }) => {
      if (overrun) test.fail(true, overrun);
      await openFoldHome(page, server.url, viewport);
      await showHomeReferences(page, references);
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

  for (const [name, viewport] of [['at 100 %', SAFARI], ['at 125 % zoom', SAFARI_125]]) {
    test(`Home in Safari ${name} scrolls, and scrolled to the end its last row ends above the tab bar`, async ({ page }) => {
      await openFoldHome(page, server.url, viewport);
      expect(await hiddenUnderTabBar(page)).toEqual([]);
      expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
    });
  }

  // On a phone the reference ranges draw inside the hero track and their words are in the honesty
  // line, so turning them on moves none of the three scales.
  for (const [name, viewport, references, overrun] of [
    ['at 100 %', INSTALLED, 'off', ''],
    ['at 100 %', INSTALLED, 'on', ''],
    ['at 125 % zoom', INSTALLED_125, 'off', 'The second hero scale ends 101 px under the player and the third 230 px'],
  ]) {
    test(`the Studio reading installed ${name} with reference ranges ${references}: the headline, the provenance and the three hero scales end above the docked player`, async ({ page }) => {
      if (overrun) test.fail(true, overrun);
      await openFoldReading(page, server.url, viewport);
      await showReadingReferences(page, references === 'on');
      expect(await readingFoldProblems(page)).toEqual([]);
    });
  }

  test('the Studio reading in Safari at 100 % scrolls to reveal the third hero scale, and its bottom scroll padding is the player and the tab bar', async ({ page }) => {
    await openFoldReading(page, server.url, SAFARI);
    await showReadingReferences(page, false);
    expect(await thirdScaleRevealProblems(page)).toEqual([]);
  });
});
