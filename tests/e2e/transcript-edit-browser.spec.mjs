// Editing the reading's words in the browser build (TRANSCRIPT-EDITING.md), the counterpart of
// transcript-edit-installed.spec.mjs: a recording restored from a backup opens offline, a word clicked and corrected stays underlined after a reload, and "Re-analyze with
// your words", which hides the head's Re-analyze until an analysis has used the saved words,
// analyzes the recording with the edited words. The release's fixture runtime
// stands in for the runtime's Python (release-fixture.mjs, `analysis`): it times the words one for
// one against Whisper's and returns SPEECH_REPORT with the words it was given as its transcript.
// The flow does not depend on the engine, so it runs in Chromium only.
import { expect, test } from './fixtures.mjs';
import { agreeToRuntimeDownload, assembleRelease, site } from './releases.mjs';
import { SPEECH_REPORT, backupFile, restoreBackup } from './seed.mjs';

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
    const take = {
      id: 'take-1',
      filename: 'take-1.wav',
      label: null,
      timestamp: '2026-10-01T10:00:00.000Z',
      has_audio: true,
      result: SPEECH_REPORT,
    };
    await restoreBackup(page, server.url, backupFile([take], { audio: true }));
    await page.evaluate(() => {
      location.hash = '#recordings/take-1';
    });
    const row = page.locator('.va-trow').filter({ hasText: 'Philip Steels,' });
    await expect(row).toBeVisible();

    await row.locator('.va-trow__word').getByText('Steels,', { exact: true }).click();
    const words = page.getByRole('textbox', { name: /^Words/ });
    await agreeToRuntimeDownload(page, words);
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
