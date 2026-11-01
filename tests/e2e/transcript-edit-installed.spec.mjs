// Editing the reading's words in the installed app (TRANSCRIPT-EDITING.md): a row's words
// are changed and kept as text, the row reads "Edited", and Re-analyze then asks the server to
// analyze with the edited words. At desktop width an open row moves to the top of the
// transcript's scrolling window and takes its own height there, storing it leaves the transcript
// where it was on the screen, and the stored row's words keep their width; on a phone a stored row
// comes up above the docked timeline. The installed app runs from this checkout
// (installed-app.mjs) with SPEECH_REPORT restored as take-1 and a long transcript as take-2;
// transcript-edit-browser.spec.mjs has the browser build's counterpart. The flow does not depend
// on the engine, so it runs in Chromium only, which also keeps the installed build to one.
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { SPEECH_REPORT, backupFile } from './seed.mjs';

// SPEECH_REPORT's one phrase twelve times, 4 s apart: twelve rows, more than the window shows.
function longReport() {
  const report = structuredClone(SPEECH_REPORT);
  const words = report.transcript.segments;
  report.transcript.segments = Array.from({ length: 12 }, (_, n) => words.map(word => (
    { ...word, start: word.start + 4 * n, end: word.end + 4 * n }))).flat();
  report.transcript.full_text = report.transcript.segments.map(word => word.text).join(' ');
  report.timeline.duration = 48;
  return report;
}

let app;

test.beforeAll(async ({ browserName, request }) => {
  test.skip(browserName !== 'chromium', 'Editing the words works the same in every engine');
  test.setTimeout(240_000);
  app = await startInstalledApp();
  const take = (n, result) => ({ id: `take-${n}`, filename: `take-${n}.wav`, label: null,
    timestamp: `2026-10-0${n}T10:00:00.000Z`, has_audio: true, result });
  const restored = await request.post(`${app.origin}/api/v1/backup/restore`,
    { multipart: { file: backupFile([take(1, SPEECH_REPORT), take(2, longReport())], { audio: true }) } });
  expect(restored.status()).toBe(200);
});

test.afterAll(async () => { await app?.close(); });

test('a row edited and kept as text reads Edited, and Re-analyze sends the edited words', async ({ page }) => {
  await page.goto(`${app.origin}#recordings/take-1`);
  const row = page.locator('.va-trow').filter({ hasText: 'Philip Steels,' });
  await row.getByRole('button', { name: /^Edit words/ }).click();
  const prompt = page.getByRole('dialog', { name: 'Use your words for the analysis?' });
  await prompt.getByRole('button', { name: 'Keep as text' }).click();
  await expect(prompt).toBeHidden();

  const words = page.getByRole('textbox', { name: 'Words' });
  await expect(words).toHaveValue('Author of The Danger Trail, Philip Steels, etc.');
  await words.fill('Author of The Danger Trail, Philip Steele, etc.');
  await words.press('Enter');
  const edited = page.locator('.va-trow').filter({ hasText: 'Philip Steele,' });
  await expect(edited.getByText('Edited', { exact: true })).toBeVisible();
  await expect(page.locator('#transcript-card .va-caption')).toHaveText('1 phrase. You edited 1.');

  const reanalyze = page.locator('#reanalyze-btn');
  await expect(reanalyze).toHaveText('Re-analyze with your words');
  await expect(reanalyze).toBeEnabled();
  const rerun = page.waitForRequest(request => request.method() === 'POST' && request.url().endsWith('/api/v1/sessions/take-1/jobs'));
  await reanalyze.click();
  expect((await rerun).postData()).toMatch(/name="transcript_source"\r\n\r\nedited\r\n/);
});

test('at desktop width an open row pushes the rows after it down, and storing it leaves the transcript where it was', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`${app.origin}#recordings/take-2`);
  const rows = page.locator('.va-trow');
  await expect(rows).toHaveCount(12);
  const card = page.locator('#transcript-card');
  await card.evaluate(node => node.scrollIntoView({ block: 'start', behavior: 'instant' }));
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  // Where the card sits on the screen: the head above it may grow, which the page absorbs.
  const cardTop = () => card.evaluate(node => node.getBoundingClientRect().top);
  const top = await cardTop();

  const row = rows.nth(3);
  await row.getByRole('button', { name: /^Edit words/ }).click();
  await page.getByRole('dialog', { name: 'Use your words for the analysis?' })
    .getByRole('button', { name: 'Keep as text' }).click();
  const words = page.getByRole('textbox', { name: 'Words' });
  await expect(words).toBeVisible();
  // The open row moves to the top of the window; its last line, Done, sits above the next row
  // and inside the window.
  const open = await row.boundingBox();
  const done = await row.getByRole('button', { name: 'Done' }).boundingBox();
  const next = await rows.nth(4).boundingBox();
  const window_ = await page.locator('.va-transcript__rows').boundingBox();
  expect(Math.abs(open.y - window_.y)).toBeLessThan(1);
  expect(next.y).toBeGreaterThanOrEqual(done.y + done.height);
  expect(done.y + done.height).toBeLessThanOrEqual(window_.y + window_.height);

  await words.fill('Author of The Danger Trail, Philip Steele, etc.');
  await words.press('Enter');
  await expect(row.getByText('Edited', { exact: true })).toBeVisible();
  expect(Math.abs(await cardTop() - top)).toBeLessThan(1);
  // In the reading at 1280 px the chip and Show original go under the words, which stay as wide
  // as an unedited row's.
  const [edited, plain] = await Promise.all([3, 2].map(n => rows.nth(n).locator('.va-trow__words').boundingBox()));
  expect(Math.abs(edited.width - plain.width)).toBeLessThan(1);
});

test('on a phone a stored row comes up above the docked timeline', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${app.origin}#recordings/take-2`);
  const rows = page.locator('.va-trow');
  await page.locator('#transcript-card').evaluate(node => node.scrollIntoView({ block: 'start', behavior: 'instant' }));
  const dock = page.locator('.va-timeline[data-docked]');
  await expect(dock).toBeVisible();
  const dockTop = (await dock.boundingBox()).y;
  // The third row's pencil just above the dock, as a person sees it before tapping.
  const row = rows.nth(2);
  const rowTop = (await row.boundingBox()).y;
  await page.evaluate(by => window.scrollBy({ top: by, behavior: 'instant' }), rowTop - (dockTop - 64));

  await row.getByRole('button', { name: /^Edit words/ }).click();
  await page.getByRole('dialog', { name: 'Use your words for the analysis?' })
    .getByRole('button', { name: 'Keep as text' }).click();
  const words = page.getByRole('textbox', { name: 'Words' });
  await words.fill('Author of The Danger Trail, Philip Steele, etc.');
  await words.press('Enter');
  await expect(row.getByRole('button', { name: 'Show original' })).toBeVisible();
  await expect(dock).toBeVisible();
  const stored = await row.boundingBox();
  expect(stored.y + stored.height).toBeLessThanOrEqual((await dock.boundingBox()).y + 1);
});
