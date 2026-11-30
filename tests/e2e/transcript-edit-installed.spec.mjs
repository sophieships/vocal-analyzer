// Correcting the reading's words in the installed app (TRANSCRIPT-EDITING.md): a click on a word
// opens its row with the caret in that word, Escape saves it, the changed word is underlined, and
// "Re-analyze with your words" in the Transcript header, which hides the head's Re-analyze, asks the server to analyze with them. At
// desktop width the open row keeps its place and its words' size, Enter saves it and opens the
// next row, and the transport stays on screen once the header gains its controls; a seek on the
// timeline scrolls the window to the phrase there. On a touch phone "Edit" makes a tap place the caret, keeps the header with Done on
// screen and keeps the timeline from docking. The installed app runs from this checkout
// (installed-app.mjs) with SPEECH_REPORT restored as take-1 and a long transcript as take-2;
// transcript-edit-browser.spec.mjs has the browser build's counterpart. The flow does not depend
// on the engine, so it runs in Chromium only, which also keeps the installed build to one.
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { SPEECH_REPORT, backupFile, longSpeechReport } from './seed.mjs';

const LINE = 'Author of The Danger Trail, Philip Steels, etc.';
const FIXED = 'Author of The Danger Trail, Philip Steele, etc.';
// Where "Steels," sits in LINE.
const STEELS = [LINE.indexOf('Steels,'), LINE.indexOf('Steels,') + 'Steels,'.length];

let app;

test.beforeAll(async ({ browserName, request }) => {
  test.skip(browserName !== 'chromium', 'Editing the words works the same in every engine');
  test.setTimeout(240_000);
  app = await startInstalledApp();
  const take = (n, result) => ({
    id: `take-${n}`,
    filename: `take-${n}.wav`,
    label: null,
    timestamp: `2026-10-0${n}T10:00:00.000Z`,
    has_audio: true,
    result,
  });
  const restored = await request.post(`${app.origin}/api/v1/backup/restore`, {
    multipart: {
      file: backupFile([take(1, SPEECH_REPORT), take(2, longSpeechReport())], { audio: true }),
    },
  });
  expect(restored.status()).toBe(200);
});

test.afterAll(async () => {
  await app?.close();
});

test('a word clicked and corrected is underlined, and Re-analyze with your words sends the edited words', async ({
  page,
}) => {
  await page.goto(`${app.origin}#recordings/take-1`);
  await page.locator('.va-trow__word').getByText('Steels,', { exact: true }).click();
  const words = page.getByRole('textbox', { name: /^Words/ });
  await expect(words).toBeFocused();
  await expect(words).toHaveValue(LINE);
  // The caret is in the clicked word.
  const caret = await words.evaluate((node) => node.selectionStart);
  expect(caret).toBeGreaterThanOrEqual(STEELS[0]);
  expect(caret).toBeLessThanOrEqual(STEELS[1]);
  await words.fill(FIXED);
  await words.press('Escape');
  await expect(words).toBeHidden();
  await expect(page.locator('.va-trow__word.is-changed')).toHaveText(['Steele,']);
  await expect(page.locator('#transcript-card .va-caption')).toHaveText(
    '1 phrase. You edited 1. Click a word to play from it or correct it.'
  );

  // One button per action: the head's Re-analyze goes while the header offers its own.
  const rerunButton = page
    .locator('#transcript-card')
    .getByRole('button', { name: 'Re-analyze with your words' });
  await expect(rerunButton).toBeVisible();
  await expect(page.locator('#reanalyze-btn')).toBeHidden();
  await expect(rerunButton).toBeEnabled();
  const rerun = page.waitForRequest(
    (request) =>
      request.method() === 'POST' && request.url().endsWith('/api/v1/sessions/take-1/jobs')
  );
  await rerunButton.click();
  expect((await rerun).postData()).toMatch(/name="transcript_source"\r\n\r\nedited\r\n/);
});

test('at desktop width an open row keeps its place and size, and Enter saves it and opens the next', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`${app.origin}#recordings/take-2`);
  const rows = page.locator('.va-trow');
  await expect(rows).toHaveCount(12);
  const card = page.locator('#transcript-card');
  await card.evaluate((node) => node.scrollIntoView({ block: 'start', behavior: 'instant' }));
  // Where the card sits on the screen: the head above it may grow, which the page absorbs.
  const cardTop = () => card.evaluate((node) => node.getBoundingClientRect().top);
  const top = await cardTop();

  const row = rows.nth(3);
  const before = await row.locator('.va-trow__words').boundingBox();
  await row.locator('.va-trow__word').getByText('Steels,', { exact: true }).click();
  const words = page.getByRole('textbox', { name: /^Words/ });
  await expect(words).toBeFocused();
  // The words become text in the same place and type.
  const open = await words.boundingBox();
  for (const key of ['x', 'y', 'width', 'height'])
    expect(Math.abs(open[key] - before[key])).toBeLessThan(1.5);

  await words.fill(FIXED);
  await words.press('Enter');
  const next = rows.nth(4).getByRole('textbox', { name: /^Words/ });
  await expect(next).toBeFocused();
  await expect(next).toHaveValue(LINE);
  expect(await next.evaluate((node) => node.selectionStart)).toBe(0);
  await next.press('Escape');
  await expect(row.locator('.va-trow__word.is-changed')).toHaveText(['Steele,']);
  await expect(rows.nth(4).locator('.va-trow__time')).toBeFocused();
  expect(Math.abs((await cardTop()) - top)).toBeLessThan(1);
  // The header's new controls take room above the rows; the unit fits again, so with the
  // transcript at the top of the screen the transport is still on it.
  await expect(card.getByRole('button', { name: 'Re-analyze with your words' })).toBeVisible();
  await card.evaluate((node) => node.scrollIntoView({ block: 'start', behavior: 'instant' }));
  await expect(page.locator('.va-player__play')).toBeInViewport({ ratio: 1 });
});

test('a seek on the timeline brings the phrase there into the transcript window', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`${app.origin}#recordings/take-2`);
  const rows = page.locator('.va-trow');
  await expect(rows).toHaveCount(12);
  await page
    .locator('#timeline-container')
    .getByRole('button', { name: 'Full', exact: true })
    .click();
  // The take's twelfth phrase runs from 44.0 to 46.84 s, so 45.4 s is inside it. Time starts at
  // the canvas's left edge and stops before the edge numbers' column, so the readout at the
  // canvas's middle gives the scale.
  const canvas = page.locator('#timeline-canvas');
  const { width } = await canvas.boundingBox();
  await canvas.hover({ position: { x: width / 2, y: 100 } });
  const [minutes, seconds] = (await page.locator('.va-timeline__readout-time').textContent())
    .split(':')
    .map(Number);
  await canvas.click({ position: { x: ((width / 2) * 45.4) / (minutes * 60 + seconds), y: 100 } });
  await expect(rows.nth(11)).toHaveClass(/is-playing/);
  // The window shows four rows and part of a fifth; it scrolls until the twelfth is inside it.
  await expect
    .poll(() =>
      page.locator('.va-transcript__rows').evaluate((list) => {
        const view = list.getBoundingClientRect();
        const row = list.querySelector('.va-trow.is-playing').getBoundingClientRect();
        return row.top >= view.top && row.bottom <= view.bottom;
      })
    )
    .toBe(true);
});

test.describe('on a touch phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test('Edit makes a tap place the caret, keeps Done on screen and the timeline undocked', async ({
    page,
  }) => {
    await page.goto(`${app.origin}#recordings/take-2`);
    const rows = page.locator('.va-trow');
    // The reading renders once the report arrives, which on a loaded host comes after the page;
    // a scroll before then leaves the transcript under the band that docks the timeline.
    await expect(rows).toHaveCount(12);
    const card = page.locator('#transcript-card');
    await card.evaluate((node) => node.scrollIntoView({ block: 'start', behavior: 'instant' }));
    const dock = page.locator('.va-timeline[data-docked]');
    await expect(dock).toBeVisible();
    // Outside editing a tap plays from the word and opens nothing.
    await rows.nth(1).locator('.va-trow__word').first().tap();
    await expect(page.getByRole('textbox', { name: /^Words/ })).toHaveCount(0);

    await card.getByRole('button', { name: 'Edit', exact: true }).tap();
    await expect(card).toHaveAttribute('data-editing', '');
    await expect(dock).toBeHidden();
    const row = rows.nth(2);
    await row.locator('.va-trow__word').getByText('Steels,', { exact: true }).tap();
    const words = page.getByRole('textbox', { name: /^Words/ });
    await expect(words).toBeFocused();
    await expect(words).toHaveValue(LINE);
    await words.fill(FIXED);

    // Further down the transcript the header, with Done, stays under the app's header.
    await page.evaluate(() => window.scrollBy({ top: 600, behavior: 'instant' }));
    const done = card.getByRole('button', { name: 'Done', exact: true });
    await expect(done).toBeInViewport();
    await done.tap();
    await expect(card).not.toHaveAttribute('data-editing', '');
    await expect(row.locator('.va-trow__word.is-changed')).toHaveText(['Steele,']);
    await expect(card.getByRole('button', { name: 'Edit', exact: true })).toBeVisible();
    // The pair at the end of the page keeps All measurements alone while the header offers Re-analyze.
    await expect(card.getByRole('button', { name: 'Re-analyze with your words' })).toBeVisible();
    const end = page.locator('#studio-end');
    await expect(end.getByRole('button', { name: 'All measurements' })).toBeVisible();
    await expect(end.getByRole('button', { name: 'Re-analyze' })).toBeHidden();
  });
});
