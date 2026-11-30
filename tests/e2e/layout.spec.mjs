// Layout behavior that depends on the compiled stylesheet, which jsdom cannot apply: Practice's
// Glance and Blind displays, its one-column layout and the phone's first screen, disabled ghost
// buttons, the Progress trend's labels, and the phone fold of a reading. shell-layout.spec.mjs covers the sidebar, the phone
// header and the tab bar, and phone-layout.spec.mjs the phone layout of every route. Runs against
// the assembled browser release (see README.md).
import { expect, test } from './fixtures.mjs';
import {
  agreeToRuntimeDownload,
  assembleRelease,
  chooseFeminineReference,
  chooseTakeSetting,
  site,
} from './releases.mjs';
import { openFoldReading, readingFoldProblems, thirdScaleRevealProblems } from './phone-fold.mjs';
import { restoreBackup, reportBackup, silentWav, skipWithoutFileSystem } from './seed.mjs';

// The phone fold is set on a 390 x 844 iPhone 13 Pro (STUDIO.md, "Fold target"). Each
// case is the CSS viewport #1085 measured in the iOS 26.1 Simulator, the same in all 3 loads. In
// the installed app the tab bar adds the 34 px home-indicator inset to its 84 px, which Playwright
// cannot apply, so that viewport is the measured innerHeight less 34 px. Page zoom at 125 % applies
// in the installed app as in Safari and divides the CSS viewport by 1.25 (390 / 1.25 = 312 px wide);
// Dynamic Type changes neither.
const INSTALLED = { width: 390, height: 763 }; // innerHeight 797, tab bar top 679
const INSTALLED_125 = { width: 312, height: 604 }; // innerHeight 638, tab bar top 520
const SAFARI = { width: 390, height: 699 }; // innerHeight 699, tab bar top 615

test.use({ baseURL: process.env.E2E_ORIGIN });

async function openPractice(page) {
  await page.goto('/#practice');
  await chooseFeminineReference(page);
  await expect(page.locator('#practice-view main')).toBeVisible();
}

test('blind feedback swaps the gauge for the Blind card, glance hides the readout, and guide shows it again', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 1280, height: 800 });
  await openPractice(page);
  const gauge = page.locator('#practice-view .gauge-zone');
  const readout = page.locator('#practice-view .va-gauge__readout');
  const card = page.getByText('Just you and your ear.', { exact: true });
  await chooseTakeSetting(page, 'Feedback', 'Guide');
  await expect(gauge).toBeVisible();
  await expect(readout).toBeVisible();
  await expect(card).toBeHidden();

  await chooseTakeSetting(page, 'Feedback', 'Glance');
  // Closing the sheet left the mouse over the gauge, where hovering peeks.
  await page.mouse.move(1, 1);
  await expect(readout).toBeHidden();
  await expect(gauge).toBeVisible();

  await chooseTakeSetting(page, 'Feedback', 'Blind');
  await expect(gauge).toBeHidden();
  await expect(card).toBeVisible();
  // At 1280 px the Blind block is at most 560 px wide and centered in the stage.
  const blind = await page.locator('#practice-view .va-blind').boundingBox();
  const stage = await page.locator('#practice-view .va-practice__stage').boundingBox();
  expect(blind.width).toBeLessThanOrEqual(560);
  expect(Math.abs(blind.x + blind.width / 2 - (stage.x + stage.width / 2))).toBeLessThanOrEqual(1);

  await chooseTakeSetting(page, 'Feedback', 'Guide');
  await expect(gauge).toBeVisible();
  await expect(readout).toBeVisible();
  await expect(card).toBeHidden();
});

// Runs in every engine, WebKit included: it needs no application store. The page's ghost buttons
// may all be hidden (the reading's Re-analyze exists only inside an open reading), so this one
// places its own pair on the page, styled only by the bundle.
test('a disabled ghost button is drawn fainter than an enabled one', async ({ page }) => {
  await page.goto('/#recordings');
  await page.evaluate(() => {
    for (const [id, disabled] of [
      ['ghost-enabled', false],
      ['ghost-disabled', true],
    ]) {
      const button = document.createElement('button');
      button.className = 'btn-ghost';
      button.id = id;
      button.disabled = disabled;
      button.textContent = id;
      document.body.appendChild(button);
    }
  });
  const enabled = page.locator('#ghost-enabled');
  const disabled = page.locator('#ghost-disabled');
  await expect(disabled).toBeDisabled();
  await expect(enabled).toBeEnabled();
  const opacity = (button) => button.evaluate((node) => Number(getComputedStyle(node).opacity));
  expect(await opacity(disabled)).toBeLessThan(await opacity(enabled));
});

// The page's ghost buttons may all be hidden, so this one places its own pair on top of the page,
// styled only by the bundle, with the color transition off so the hovered color is final.
test('hovering a disabled ghost button leaves it unlit, while an enabled one lights up', async ({
  page,
}) => {
  await page.goto('/#recordings');
  await page.evaluate(() => {
    for (const [id, disabled, left] of [
      ['ghost-enabled', false, '0'],
      ['ghost-disabled', true, '200px'],
    ]) {
      const button = document.createElement('button');
      button.className = 'btn-ghost';
      button.id = id;
      button.disabled = disabled;
      button.textContent = id;
      button.setAttribute(
        'style',
        `position:fixed;top:0;left:${left};z-index:1000;transition:none`
      );
      document.body.appendChild(button);
    }
  });
  // The highlight changes the border and the background; reports which of the two changed.
  const lit = async (id) => {
    const button = page.locator(`#${id}`);
    const read = () =>
      button.evaluate((node) => {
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

test('at phone width a running analysis shows its status and Cancel, and the header does not overflow', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto('/#recordings');
  // The first recording downloads the runtime once the consent is agreed, and its analysis ends.
  await page.locator('#file-input').setInputFiles(silentWav());
  await agreeToRuntimeDownload(page, page.locator('#studio-notices .va-notice--progress'));
  await expect(page.locator('#studio-notices .va-notice--progress')).toHaveCount(0);
  // Holding the installed runtime package's lock then keeps the next analysis waiting for its
  // runtime. A route cannot hold the download instead: Firefox does not route the service
  // worker's requests.
  const { runtimeId } = await (await page.request.get('/release.json')).json();
  await page.evaluate(
    (name) =>
      new Promise((granted) => {
        void navigator.locks.request(name, () => {
          granted();
          return new Promise(() => {});
        });
      }),
    `vocal-package:${runtimeId}`
  );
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
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  expect(overflow).toBe(0);
});

test('at phone width the Progress trend chart labels are at least 11 px', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await restoreBackup(
    page,
    '/',
    reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z'])
  );
  await page.evaluate(() => {
    location.hash = '#progress';
  });
  const chart = page.locator('#progress-view .va-trend-chart');
  await expect(chart).toBeVisible();
  // The chart is redrawn at its rendered width after layout, so the size is polled.
  const smallestLabel = () =>
    chart.evaluate((svg) =>
      Math.min(
        ...[...svg.querySelectorAll('text')].map(
          (text) => parseFloat(getComputedStyle(text).fontSize) * text.getScreenCTM().a
        )
      )
    );
  await expect.poll(smallestLabel).toBeGreaterThanOrEqual(11);
  expect(await chart.locator('text').count()).toBeGreaterThan(0);
});

// On desktop the page is one window tall and the chart takes the height the title, the controls and
// the legend leave (PROGRESS.md, #1298): at 1920 x 1080 the frame's chart is 801 px.
test('at desktop width the Progress chart takes the height the window leaves', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await restoreBackup(
    page,
    '/',
    reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z'])
  );
  await page.evaluate(() => {
    location.hash = '#progress';
  });
  const chart = page.locator('#progress-view .va-trend-chart');
  await expect(chart).toBeVisible();
  // The chart is redrawn at its rendered size after layout, so the drawn height is polled.
  const drawnHeight = () => chart.evaluate((svg) => svg.viewBox.baseVal.height);
  await expect.poll(drawnHeight).toBeGreaterThan(700);
  const box = await chart.boundingBox();
  expect(Math.abs(box.height - (await drawnHeight()))).toBeLessThanOrEqual(1);
  expect(box.width).toBeGreaterThan(1500);
  // The page itself ends at the window's foot; the browser build's license links follow it.
  const pageBottom = await page
    .locator('#progress-view main')
    .evaluate((main) => main.getBoundingClientRect().bottom);
  expect(pageBottom).toBe(1080);
  // A shorter window gives the chart less height, down to 320 px.
  await page.setViewportSize({ width: 1280, height: 500 });
  await expect.poll(drawnHeight).toBe(320);
});

// With two speaker-similarity points the Metric control offers a fourth option, Similarity
// (progress/trend.ts). The browser release has no speaker similarity, so the test adds that segment
// the way trend.ts does; the four segments then sit on one row at both phone widths.
test('at phone width the Progress Metric control keeps its four segments on one row', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await restoreBackup(
    page,
    '/',
    reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z'])
  );
  await page.evaluate(() => {
    location.hash = '#progress';
  });
  const metric = page
    .locator('#progress-view .va-trend')
    .getByRole('group', { name: 'Metric', exact: true });
  await expect(metric.getByRole('button')).toHaveText(['Pitch', 'Resonance', 'Expressiveness']);
  await metric.evaluate((group) => {
    const similarity = group.lastElementChild.cloneNode();
    similarity.textContent = 'Similarity';
    group.append(similarity);
  });
  for (const width of [390, 375]) {
    await page.setViewportSize({ width, height: 740 });
    const tops = await metric
      .getByRole('button')
      .evaluateAll((buttons) => buttons.map((button) => button.getBoundingClientRect().top));
    expect(new Set(tops).size, `${width} px`).toBe(1);
  }
});

// At desktop width free practice is one column: the exercise's target block sits under the stage
// from its left edge at the 45 rem reading measure (720 px; the stage is wider at 1280, #1298), and
// names the goal band apart from this exercise's target (#954, X04).
test('at desktop width Practice is one column and names your band under the stage beside the exercise target', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 1280, height: 800 });
  await openPractice(page);
  await page.getByRole('combobox', { name: 'Exercise', exact: true }).selectOption('chant');
  const extras = page.locator('#practice-view .va-practice__extras');
  const band = await page.locator('#practice-view .va-band-line__value').textContent();
  expect(band).toMatch(/^\d+–\d+ Hz$/);
  // A fresh profile has no recordings: Chant holds the default 180 Hz, ±95 cents is about 170–190 Hz.
  await expect(extras).toContainText(
    `Your band${band}This exercise's target180 Hz ±95 cents, about 170–190 HzDefault anchor (180 Hz)`
  );
  const stage = await page.locator('#practice-view .va-practice__stage').boundingBox();
  const box = await extras.boundingBox();
  expect(box.y).toBeGreaterThanOrEqual(stage.y + stage.height);
  expect(Math.abs(box.x - stage.x)).toBeLessThanOrEqual(1);
  expect(stage.width).toBeGreaterThan(720);
  expect(Math.abs(box.width - 720)).toBeLessThanOrEqual(1);
  // Free practice has no target block, so the block takes no space.
  await page.getByRole('combobox', { name: 'Exercise', exact: true }).selectOption('');
  await expect(extras).toBeHidden();
});

// On a 390 x 844 phone at rest, Practice fills the first screen and its transport ends it: Start
// sits above the tab bar with no scroll, and below the gauges.
test('on an 844 px phone Start sits at the end of the first screen, above the tab bar', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await openPractice(page);
  await page.evaluate(() => window.scrollTo(0, 0));
  const start = await page
    .locator('#practice-view .va-transport')
    .getByRole('button', { name: 'Start', exact: true })
    .boundingBox();
  const tabs = await page.locator('body > nav.va-tabbar').boundingBox();
  const gauges = await page.locator('#practice-view .va-practice__gauges').boundingBox();
  expect(start.y + start.height).toBeLessThanOrEqual(tabs.y);
  expect(start.y).toBeGreaterThanOrEqual(gauges.y + gauges.height);
});

// The "Today's session" entry button carries the plan's title. At phone width with 200% text it
// wraps inside the viewport; at desktop width it stays one line inside the exercise picker (#971).
test("the Today's session entry wraps at phone width and 200% text and stays one line on a desktop", async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  // A fresh profile has no recordings, so Practice offers the catalog's feminine plan.
  const pill = page.getByRole('button', {
    name: "Today's session is ready: Higher pitch",
    exact: true,
  });
  const bar = page.locator('#practice-view .va-exercise-picker');

  await page.setViewportSize({ width: 375, height: 667 });
  await openPractice(page);
  await expect(pill).toBeVisible();
  await page.addStyleTag({ content: ':root { font-size: 200% !important; }' });
  const { x, width } = await pill.boundingBox();
  expect(x).toBeGreaterThanOrEqual(0);
  expect(x + width).toBeLessThanOrEqual(375);
  expect(await bar.evaluate((node) => node.scrollWidth - node.clientWidth)).toBe(0);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    )
  ).toBe(0);

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.reload();
  await expect(pill).toBeVisible();
  const pillBox = await pill.boundingBox();
  const picker = await bar.boundingBox();
  // One line of text: the label lays out in a single line box.
  expect(
    await pill.evaluate((node) => {
      const range = document.createRange();
      range.selectNodeContents(node.firstChild);
      return range.getClientRects().length;
    })
  ).toBe(1);
  // Inside the picker's card.
  expect(pillBox.x).toBeGreaterThanOrEqual(picker.x);
  expect(pillBox.x + pillBox.width).toBeLessThanOrEqual(picker.x + picker.width);
});

test('Tab draws a visible outline on the Practice exercise picker in forced colors', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  await page.emulateMedia({ forcedColors: 'active' });
  await openPractice(page);
  const select = page.getByRole('combobox', { name: 'Exercise', exact: true });
  const face = page.locator('.va-exercise-picker__main');
  await select.focus();
  await page.keyboard.press('Shift+Tab');
  await expect(face).toHaveCSS('outline-style', 'none');

  await page.keyboard.press('Tab');
  await expect(select).toBeFocused();
  await expect(face).toHaveCSS('outline-style', 'solid');
  await expect(face).toHaveCSS('outline-width', '2px');
});

// The phone fold (#1085): at the top of a reading, what must show above the player docked on the
// tab bar. The release's fixture runtime presents a saved report unchanged. Each fit below that
// overruns is marked failing with its overrun, measured in Chromium, until the layout fits. The
// 29 Oct 2026 frames put the recording's name, date and length on the page under a Back-only
// header, which costs the first screen two lines; the 44 px play bar (it was 69 px) gave 25 px
// back.
test.describe('the phone folds', () => {
  let server;
  test.beforeAll(async () => {
    server = await site(await assembleRelease({ pyodide: true, exercises: true }));
  });
  test.afterAll(async () => {
    await server?.close();
  });

  for (const [name, viewport, overrun] of [
    ['at 100 %', INSTALLED, 'The third hero scale ends 12 px under the player'],
    [
      'at 125 % zoom',
      INSTALLED_125,
      'The second hero scale ends 118 px under the player and the third 247 px',
    ],
  ]) {
    test(`the Studio reading installed ${name}: the headline, the provenance and the three hero scales end above the docked player`, async ({
      page,
    }) => {
      if (overrun) test.fail(true, overrun);
      await openFoldReading(page, server.url, viewport);
      expect(await readingFoldProblems(page)).toEqual([]);
    });
  }

  test('the Studio reading in Safari at 100 % scrolls to reveal the third hero scale, and its bottom scroll padding is the player and the tab bar', async ({
    page,
  }) => {
    await openFoldReading(page, server.url, SAFARI);
    expect(await thirdScaleRevealProblems(page)).toEqual([]);
  });
});
