// Editing the reading's words in the browser build (TRANSCRIPT-EDITING.md), the counterpart of
// transcript-edit-installed.spec.mjs: a recording restored from a backup opens offline, a word clicked and corrected stays underlined after a reload, and "Re-analyze with
// your words", which hides the head's Re-analyze until an analysis has used the saved words,
// analyzes the recording with the edited words. The release's fixture runtime
// returns SPEECH_REPORT with the edited words as its transcript.
// The flow does not depend on the engine, so it runs in Chromium only.
import { expect, test } from './fixtures.mjs';
import { assembleRelease, site, watchRuntimeRequests, applicationCaches } from './releases.mjs';
import { removeRuntime, runtimePackage } from './runtime/studio.mjs';
import { SPEECH_REPORT, reportBackup, restoreBackup } from './seed.mjs';

// The sessions in the application store (web/app/storage/README.md).
const storedSessions = (page) =>
  page.evaluate(async () => {
    const done = (request) =>
      new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const db = await done(indexedDB.open('vocal-analyzer'));
    try {
      return await done(db.transaction('sessions').objectStore('sessions').getAll());
    } finally {
      db.close();
    }
  });

test('a corrected word stays underlined after a reload, and Re-analyze with your words analyzes it', async ({
  page,
  browserName,
}) => {
  test.skip(browserName !== 'chromium', 'Editing the words works the same in every engine');
  test.setTimeout(120_000);
  const { dir } = await assembleRelease({ pyodide: true, analysis: SPEECH_REPORT });
  const server = await site({ dir });
  try {
    const row = await openTranscript(page, server.url);
    await row.locator('.va-trow__word').getByText('Steels,', { exact: true }).click();
    const words = page.getByRole('textbox', { name: /^Words/ });
    await expect(words).toHaveValue('Author of The Danger Trail, Philip Steels, etc.');
    await words.fill('Author of The Danger Trail, Philip Steele, etc.');
    await words.press('Escape');
    const changed = page.locator('.va-trow__word.is-changed');
    await expect(changed).toHaveText(['Steele,']);
    await expect(page.locator('#transcript-card .va-caption')).toHaveText(
      '1 phrase. You edited 1. Click a word to play from it or correct it.'
    );

    // The edit is stored with the recording: it reads the same after a reload.
    await page.reload();
    await expect(changed).toHaveText(['Steele,']);
    const card = page.locator('#transcript-card');
    await expect(card.getByRole('button', { name: "Show Whisper's words" })).toBeVisible();

    const head = page.locator('#reanalyze-btn');
    const rerunButton = card.getByRole('button', { name: 'Re-analyze with your words' });
    await expect(head).toBeHidden();
    await rerunButton.click();
    await page.getByRole('button', { name: 'Download and continue' }).click();
    // The re-analysis replaces take-1 with a new recording analyzed with the edited words, which
    // carries the edit marked as used by its job.
    await expect
      .poll(async () => (await storedSessions(page)).map((row) => row.session.id))
      .not.toEqual(['take-1']);
    const [rerun, ...others] = await storedSessions(page);
    expect(others).toEqual([]);
    expect(rerun.session.result.transcript.segments.map((word) => word.text).join(' ')).toBe(
      'Author of The Danger Trail, Philip Steele, etc.'
    );
    expect(rerun.session.result.provenance).toMatchObject({
      transcript_source: 'edited',
      edited_word_count: 1,
      rerun_of: 'take-1',
    });
    expect(rerun.editedTranscript.consumed_by).toMatchObject({
      method_version: '1',
      job_id: rerun.session.id,
    });
    expect(rerun.editedTranscript.words.map((word) => word.text)).toContain('Steele,');
    // The analysis used the saved words, so the header's button goes and the head's Re-analyze is back.
    await expect(head).toBeEnabled();
    await expect(head).toBeVisible();
    await expect(head).toHaveText('Re-analyze');
    await expect(rerunButton).toBeHidden();
  } finally {
    await server.close();
  }
});

async function openTranscript(page, url) {
  await restoreBackup(page, url, reportBackup(['2026-10-01T10:00:00.000Z']));
  await page.evaluate(() => {
    location.hash = '#recordings/take-1';
  });
  const row = page.locator('.va-trow').filter({ hasText: 'Philip Steels,' });
  await expect(row).toBeVisible();
  return row;
}

test('an open transcript saves edits offline after removing the analyzer', async ({
  page,
  context,
  browserName,
}) => {
  test.skip(browserName !== 'chromium', 'The offline edit regression runs in Chromium');
  test.setTimeout(120_000);
  const { dir, release } = await assembleRelease({ pyodide: true, analysis: SPEECH_REPORT });
  const server = await site({ dir });
  try {
    const row = await openTranscript(page, server.url);
    const settings = await context.newPage();
    await settings.goto(server.url + '#settings');
    const runtime = runtimePackage(settings);
    await runtime.getByRole('button', { name: 'Install' }).click();
    await expect(runtime.getByRole('status')).toHaveText(/^Installed\. /);
    await removeRuntime(settings);
    await expect(runtimePackage(settings).getByRole('status')).toHaveText('Ready to install');
    await settings.close();
    expect(await applicationCaches(page, /^vocal-package-/)).toEqual([]);

    const requests = watchRuntimeRequests(context, release);
    await context.setOffline(true);
    await row.locator('.va-trow__word').getByText('Steels,', { exact: true }).click();
    const words = page.getByRole('textbox', { name: /^Words/ });
    await words.fill('Author of The Danger Trail, Philip Steele, etc.');
    await words.press('Escape');
    await expect(page.locator('.va-trow__word.is-changed')).toHaveText(['Steele,']);
    await expect
      .poll(async () => (await storedSessions(page))[0].editedTranscript?.words.map((w) => w.text))
      .toContain('Steele,');
    await expect(
      page.getByRole('dialog', { name: 'Download the analyzer to this browser?' })
    ).toHaveCount(0);
    expect(requests.list()).toEqual([]);
  } finally {
    await server.close();
  }
});
