// Editing the reading's words in the installed app (TRANSCRIPT-EDITING.md): a row's words
// are changed and kept as text, the row reads "Edited", and Re-analyze then asks the server to
// analyze with the edited words. The installed app runs from this checkout (installed-app.mjs)
// with SPEECH_REPORT restored as take-1; the browser build cannot edit words yet. The flow does
// not depend on the engine, so it runs in Chromium only, which also keeps the installed build to
// one.
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { reportBackup } from './seed.mjs';

let app;

test.beforeAll(async ({ browserName, request }) => {
  test.skip(browserName !== 'chromium', 'Editing the words works the same in every engine');
  test.setTimeout(240_000);
  app = await startInstalledApp();
  const restored = await request.post(`${app.origin}/api/v1/backup/restore`,
    { multipart: { file: reportBackup(['2026-10-01T10:00:00.000Z']) } });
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
