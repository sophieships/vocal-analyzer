// The reading's unit (STUDIO.md, Reading item 1 and Phone reading): the transcript, the timeline
// and the transport under its lanes, pinned to the window's foot while its place is below the edge. On a phone the transport is the play bar docked on the tab
// bar, and the timeline docks above it while the transcript is on screen. The fixture report has
// one phrase; its recording is one second of silence.
import { contrast } from '../test_web/token-contrast.mjs';
import { expect, test } from './fixtures.mjs';
import { openFoldReading } from './phone-fold.mjs';
import { assembleRelease, site } from './releases.mjs';
import { longSpeechReport, SPEECH_REPORT, untranscribedReport } from './seed.mjs';

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease({ pyodide: true, exercises: true }));
});
test.afterAll(async () => {
  await server?.close();
});

const bottomOf = (page, id) =>
  page.evaluate((id) => document.getElementById(id).getBoundingClientRect().bottom, id);
const topOf = (page, id) =>
  page.evaluate((id) => document.getElementById(id).getBoundingClientRect().top, id);
const showTranscript = (page) =>
  page
    .locator('#transcript-card')
    .evaluate((node) => node.scrollIntoView({ block: 'start', behavior: 'instant' }));

for (const theme of ['light', 'dark']) {
  test(`a transcript phrase at 0% inside keeps a visible track in the ${theme} theme`, async ({
    page,
  }) => {
    await page.addInitScript((choice) => {
      localStorage.setItem('va-theme', choice);
    }, theme);
    const report = structuredClone(SPEECH_REPORT);
    report.timeline.pitch_contour = [
      [0.5, 120],
      [1, 120],
      [1.5, 120],
      [2, 120],
    ];
    await openFoldReading(page, server.url, { width: 1280, height: 800 }, report);
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    const transcript = page.locator('#transcript-card');
    await expect(transcript.getByText('0% inside', { exact: true })).toBeVisible();
    const [track, surface] = await transcript
      .locator('.va-trow__bar')
      .evaluate((bar) =>
        [bar, document.body].map((node) =>
          getComputedStyle(node).backgroundColor.match(/\d+/g).map(Number)
        )
      );
    expect(contrast(track, surface)).toBeGreaterThanOrEqual(3);
  });
}

test('from 640 px the transcript, the timeline and the transport stack in that order, and a short transcript gives its room to the lanes', async ({
  page,
}) => {
  // 780 px keeps the lanes under their most, 1.4 times full (364 px), which would end the unit
  // short of the window's edge: at 800 px one row leaves them 368 px.
  await openFoldReading(page, server.url, { width: 1280, height: 780 });
  const player = page.getByRole('region', { name: 'Player' });
  // The total is the recording's length once its audio is in.
  await expect(player.locator('.va-player__total')).toHaveText('0:01');
  await expect(player.locator('.va-player__of')).toBeHidden();
  await showTranscript(page);
  expect(await topOf(page, 'transcript-card')).toBeLessThan(
    await topOf(page, 'timeline-container')
  );
  expect(await topOf(page, 'timeline-container')).toBeLessThan(await topOf(page, 'studio-player'));
  // One row leaves the lanes more than their full 150 + 110 px, so they grow past the canvas's full
  // 20 (the pitch lane's name) + 150 + 36 + 110 + 36 + 28 (words) + 22 (axis) = 402 px, and the unit
  // ends at the window's lower edge, short of it only by the lanes' rounding down.
  await expect
    .poll(() => page.locator('#timeline-canvas').evaluate((canvas) => canvas.offsetHeight))
    .toBeGreaterThan(402);
  const unit = (await bottomOf(page, 'studio-player')) - (await topOf(page, 'transcript-card'));
  expect(unit).toBeLessThanOrEqual(780);
  expect(unit).toBeGreaterThan(777);
});

// From 640 px the transport is pinned to the window's foot while its place under the time axis is
// below the edge (RECORDINGS-COMPONENTS.md, Play bar): the same bar, so the page has one Play.
const play = (page) => page.getByRole('button', { name: 'Play', exact: true });
const inViewport = (locator) =>
  locator.evaluate((node) => {
    const box = node.getBoundingClientRect();
    return box.top >= 0 && box.left >= 0 && box.bottom <= innerHeight && box.right <= innerWidth;
  });

for (const viewport of [
  { width: 1280, height: 800 },
  { width: 1890, height: 1460 },
]) {
  test(`at ${viewport.width} × ${viewport.height} Play is on the first screen, and the bar returns to its place under the time axis`, async ({
    page,
  }) => {
    await openFoldReading(page, server.url, viewport, longSpeechReport());
    await expect(page.locator('.va-trow')).toHaveCount(12);
    await expect(play(page)).toHaveCount(1);
    const bar = page.locator('#studio-player');
    await expect.poll(() => inViewport(play(page))).toBe(true);
    await expect(bar).toHaveAttribute('data-pinned', '');
    // Pinned, it spans the reading's column, beside the library rail.
    const [pinned, transcript] = await Promise.all([
      bar.boundingBox(),
      page.locator('#transcript-card').boundingBox(),
    ]);
    expect([Math.round(pinned.x), Math.round(pinned.width)]).toEqual([
      Math.round(transcript.x),
      Math.round(transcript.width),
    ]);

    await showTranscript(page);
    await expect(bar).not.toHaveAttribute('data-pinned', '');
    const axis = await bottomOf(page, 'timeline-canvas');
    const top = await topOf(page, 'studio-player');
    expect(top).toBeGreaterThanOrEqual(axis);
    expect(top - axis).toBeLessThan(16);
    await expect(play(page)).toHaveCount(1);
  });
}

test('with the text at 200 % Play is on the first screen, and it stays there when the head alone is taller than the window', async ({
  page,
}) => {
  await page.addInitScript(() => {
    document.addEventListener('DOMContentLoaded', () => {
      document.documentElement.style.fontSize = '200%';
    });
  });
  await openFoldReading(page, server.url, { width: 1280, height: 800 }, longSpeechReport());
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).fontSize)).toBe(
    '32px'
  );
  const bar = page.locator('#studio-player');
  await expect.poll(() => inViewport(play(page))).toBe(true);
  await expect(bar).toHaveAttribute('data-pinned', '');
  // The bar sticks within the reading, so a head taller than the window does not carry it away.
  await page.locator('#studio-top').evaluate((node) => {
    node.style.minHeight = '1200px';
  });
  expect(await page.locator('#studio-top').evaluate((node) => node.offsetHeight)).toBeGreaterThan(
    800
  );
  await page.evaluate(() => window.scrollTo({ top: 300, behavior: 'instant' }));
  await expect.poll(() => inViewport(play(page))).toBe(true);
  await expect(bar).toHaveAttribute('data-pinned', '');
});

test('pressing Play while the bar is pinned plays without scrolling the page', async ({ page }) => {
  await openFoldReading(page, server.url, { width: 1280, height: 800 }, longSpeechReport());
  await expect.poll(() => inViewport(play(page))).toBe(true);
  await expect(play(page)).toBeEnabled();
  const before = await page.evaluate(() => scrollY);
  // A press where Play is drawn, as a pointer makes it: a locator's click scrolls the button clear
  // of the page's bottom scroll padding first.
  const box = await play(page).boundingBox();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(page.getByRole('button', { name: 'Pause', exact: true })).toBeVisible();
  expect(await page.evaluate(() => scrollY)).toBe(before);
  // Tab from Play to the scrub stays on the bar, and the page stays where it was.
  await page.keyboard.press('Tab');
  await expect(page.getByRole('slider', { name: 'Seek within recording' })).toBeFocused();
  expect(await page.evaluate(() => scrollY)).toBe(before);
});

test("a row's time reached with Tab while the bar is pinned scrolls clear of the bar", async ({
  page,
}) => {
  await openFoldReading(page, server.url, { width: 1280, height: 800 }, longSpeechReport());
  const bar = page.locator('#studio-player');
  await expect(bar).toHaveAttribute('data-pinned', '');
  // The first row's time that the pinned bar covers on load, and the time before it.
  const covered = await page.evaluate(() => {
    const top = document.getElementById('studio-player').getBoundingClientRect().top;
    return [...document.querySelectorAll('.va-trow__time')].findIndex(
      (time) => time.getBoundingClientRect().bottom > top
    );
  });
  expect(covered).toBeGreaterThan(0);
  const times = page.locator('.va-trow__time');
  await times.nth(covered - 1).focus();
  // Tab from the time before reaches the row's words or its time; Tab on until the time has focus.
  for (
    let presses = 0;
    presses < 4 && !(await times.nth(covered).evaluate((node) => node === document.activeElement));
    presses += 1
  ) {
    await page.keyboard.press('Tab');
  }
  await expect(times.nth(covered)).toBeFocused();
  const [time, pinned] = await Promise.all([times.nth(covered).boundingBox(), bar.boundingBox()]);
  expect(time.y + time.height).toBeLessThanOrEqual(pinned.y);
});

test('on a phone the play bar reads the time of the total, and the timeline docks above it only while the transcript is on screen', async ({
  page,
}) => {
  await openFoldReading(page, server.url, { width: 390, height: 763 });
  const bar = page.getByRole('region', { name: 'Player' });
  await expect(bar.locator('.va-player__now')).toHaveText('0:00');
  await expect(bar.locator('.va-player__of')).toBeVisible();
  await expect(bar.locator('.va-player__total')).toHaveText('0:01');
  const timeline = page.locator('#timeline-container');
  await expect(timeline).toBeHidden();

  await showTranscript(page);
  await expect(timeline).toHaveAttribute('data-docked', '');
  await expect(timeline).toBeVisible();
  const [docked, barBox] = [await timeline.boundingBox(), await bar.boundingBox()];
  expect([Math.round(docked.x), Math.round(docked.width)]).toEqual([0, 390]);
  expect(Math.round(docked.y + docked.height - barBox.y)).toBe(0);
  // The compact lanes, 56 and 48 px with 12 px after each, then the words lane and the axis.
  await expect
    .poll(() => page.locator('#timeline-canvas').evaluate((canvas) => canvas.offsetHeight))
    .toBe(178);
  // The caption names the window, here the whole 3.4 s take; the title, Explain and the zoom steps
  // stay off the dock.
  await expect(timeline.locator('.va-timeline__caption')).toHaveText('Whole recording, 0:03');
  expect(
    (await timeline.getByRole('heading', { name: 'Timeline' }).boundingBox()).width
  ).toBeLessThanOrEqual(1);

  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await expect(timeline).toBeHidden();
});

test('on a phone a take without a transcript shows its timeline in the page, and it never docks', async ({
  page,
}) => {
  await openFoldReading(page, server.url, { width: 390, height: 844 }, untranscribedReport());
  await expect(page.locator('#transcript-card')).toBeHidden();
  const timeline = page.locator('#timeline-container');
  await timeline.scrollIntoViewIfNeeded();
  await expect(timeline).toBeVisible();
  await expect(timeline.getByRole('heading', { name: 'Timeline' })).toBeVisible();
  // Under the three numbers and above the buttons at the page's end, inside the 16 px gutters.
  // Firefox can give the shared edge of two touching boxes as two different floats (202.89999 and
  // 202.90002 px on Linux), so the edges are compared to 0.01 px.
  expect(await topOf(page, 'timeline-container')).toBeGreaterThanOrEqual(
    (await bottomOf(page, 'studio-top')) - 0.01
  );
  expect(await bottomOf(page, 'timeline-container')).toBeLessThanOrEqual(
    (await topOf(page, 'studio-end')) + 0.01
  );
  const canvas = await page.locator('#timeline-canvas').boundingBox();
  expect([Math.round(canvas.x), Math.round(canvas.width)]).toEqual([16, 358]);
  // The pitch lane's name, the 100 and 72 px lanes 20 px apart and the axis, with no words lane.
  await expect
    .poll(() => page.locator('#timeline-canvas').evaluate((node) => node.offsetHeight))
    .toBe(234);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    )
  ).toBe(0);
  // Keyboard focus in the timeline leaves it in the page.
  await timeline.getByRole('button', { name: 'Zoom in' }).focus();
  await page.keyboard.press('Tab');
  await expect(timeline).not.toHaveAttribute('data-docked', '');
});

test('on a phone the docked timeline covers the footer links that scroll under it', async ({
  page,
}) => {
  await openFoldReading(page, server.url, { width: 390, height: 844 });
  await showTranscript(page);
  const timeline = page.locator('#timeline-container');
  await expect(timeline).toHaveAttribute('data-docked', '');
  await expect(page.locator('#release-links a')).toHaveCount(2);
  // What the window shows at the middle of each footer link the dock's box contains.
  const shown = await page.evaluate(() => {
    const dock = document.getElementById('timeline-container');
    const box = dock.getBoundingClientRect();
    return [...document.querySelectorAll('#release-links a')].map((link) => {
      const { left, top, width, height } = link.getBoundingClientRect();
      const [x, y] = [left + width / 2, top + height / 2];
      return y > box.top && y < box.bottom
        ? dock.contains(document.elementFromPoint(x, y))
        : 'clear of the dock';
    });
  });
  expect(shown).toEqual([true, true]);
});

// All measurements takes the reading's place and Back returns to the reading where it was left.
test("All measurements opens in the reading's place and Back returns to the same scroll position", async ({
  page,
}) => {
  await openFoldReading(page, server.url, { width: 390, height: 763 });
  // The phone's button is at the page's end, so pressing it leaves the reading scrolled.
  const open = page
    .locator('.va-reading__actions[data-place="end"]')
    .getByRole('button', { name: 'All measurements' });
  await open.scrollIntoViewIfNeeded();
  const before = await page.evaluate(() => window.scrollY);
  expect(before).toBeGreaterThan(0);
  await open.click();
  const measures = page.getByRole('region', { name: 'All measurements' });
  await expect(measures).toBeVisible();
  await expect(page.locator('#transcript-card')).toBeHidden();
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  await page
    .locator('body > header.va-header')
    .getByRole('button', { name: /^Back to / })
    .click();
  await expect(measures).toBeHidden();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(before);
});

// In Select mode the checkbox stands left of the row; the name, the caption and the value with its
// inline scale start at one edge right of it, wherever the value goes under the name: a phone, and
// the library rail beside a reading at 1280 px.
test('in Select mode each recording row keeps one left edge right of its checkbox', async ({
  page,
}) => {
  await openFoldReading(page, server.url, { width: 1280, height: 844 });
  const library = page.getByRole('region', { name: 'Recordings' });
  await library.getByRole('button', { name: 'Select', exact: true }).click();
  const row = library.getByRole('listitem').first();
  await expect(row.locator('.va-row__check')).toBeVisible();
  const edges = async () => {
    const [check, name, value] = await Promise.all(
      ['.va-row__check', '.va-row__name', '.va-row__value'].map((part) =>
        row.locator(part).boundingBox()
      )
    );
    expect(name.x).toBeGreaterThan(check.x + check.width);
    return [Math.round(value.x), Math.round(name.x)];
  };
  const [rail, railName] = await edges();
  expect(rail).toBe(railName);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${server.url}#recordings`);
  await page.reload();
  await library.getByRole('button', { name: 'Select', exact: true }).click();
  await expect(row.locator('.va-row__check')).toBeVisible();
  const [phone, phoneName] = await edges();
  expect(phone).toBe(phoneName);
});
