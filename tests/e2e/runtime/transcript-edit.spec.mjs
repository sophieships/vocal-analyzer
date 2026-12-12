// Editing the reading's words with the real acoustic runtime: a recording restored from a backup
// is re-analyzed with the person's words. The runtime's Python times the corrected word when the
// edit is saved (the worker's edit-transcript request) and measures the word-aligned formants
// over the edited words in the re-analysis. transcript-edit-browser.spec.mjs covers the same flow
// with the fixture runtime.
import { readFileSync } from 'node:fs';
import { expect, test } from '../fixtures.mjs';
import { agreeToRuntimeDownload } from '../releases.mjs';
import { SPEECH_REPORT, backupFile, restoreBackup } from '../seed.mjs';
import {
  SPEECH_WAV,
  expectSpeechMedian,
  libraryRows,
  medianPitch,
  recordingFiles,
  reportNotices,
} from './studio.mjs';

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

test('Re-analyze with your words analyzes the recording with the edited words', async ({
  page,
}) => {
  test.setTimeout(300_000);
  // SPEECH_REPORT is the installed app's report of SPEECH_WAV, with Whisper's words.
  const take = {
    id: 'take-1',
    filename: 'cmu-slt-a0001.wav',
    label: null,
    timestamp: '2026-10-01T10:00:00.000Z',
    has_audio: true,
    result: SPEECH_REPORT,
  };
  await restoreBackup(
    page,
    process.env.E2E_ORIGIN,
    backupFile([take], { audio: readFileSync(SPEECH_WAV) })
  );
  await page.evaluate(() => {
    location.hash = '#recordings/take-1';
  });
  const row = page.locator('.va-trow').filter({ hasText: 'Philip Steels,' });
  await expect(row).toBeVisible();

  await row.locator('.va-trow__word').getByText('Steels,', { exact: true }).click();
  const words = page.getByRole('textbox', { name: /^Words/ });
  await agreeToRuntimeDownload(page, words);
  await words.fill('Author of The Danger Trail, Philip Steele, etc.');
  await words.press('Escape');
  await expect(page.locator('.va-trow__word.is-changed')).toHaveText(['Steele,']);

  await page
    .locator('#transcript-card')
    .getByRole('button', { name: 'Re-analyze with your words' })
    .click();
  await expect
    .poll(async () => (await storedSessions(page)).map((row) => row.session.id), {
      timeout: 240_000,
    })
    .not.toEqual(['take-1']);
  const [rerun, ...others] = await storedSessions(page);
  expect(others).toEqual([]);
  const result = rerun.session.result;
  expect(result.provenance).toMatchObject({
    transcript_source: 'edited',
    edited_word_count: 1,
    rerun_of: 'take-1',
  });
  expect(rerun.editedTranscript.consumed_by).toMatchObject({
    method_version: '1',
    job_id: rerun.session.id,
  });
  // One word replaced one word, so every word keeps Whisper's timing: the corrected word takes
  // the span of "Steels," (1.96–2.5 s) and the other seven keep their own.
  const timedWords = [
    ['Author', 0, 0.5],
    ['of', 0.5, 0.74],
    ['The', 0.74, 0.86],
    ['Danger', 0.86, 1.12],
    ['Trail,', 1.12, 1.5],
    ['Philip', 1.78, 1.96],
    ['Steele,', 1.96, 2.5],
    ['etc.', 2.62, 2.84],
  ];
  const spans = (segments) => segments.map(({ text, start, end }) => [text, start, end]);
  expect(result.transcript.full_text).toBe('Author of The Danger Trail, Philip Steele, etc.');
  expect(spans(result.transcript.segments)).toEqual(timedWords);
  expect(spans(result.timeline.word_segments)).toEqual(timedWords);
  // The runtime measured the word-aligned formants over the edited words: one row per word, the
  // seventh now labeled "Steele," and measured on voiced frames of the corrected word's span.
  const vowels = result.transcript.vowel_formants;
  expect(vowels.map((row) => [row.segment.text, row.segment.start, row.segment.end])).toEqual(
    timedWords
  );
  const steele = vowels[6];
  expect(steele.num_frames).toBeGreaterThan(0);
  expect(steele.f1_median).toBeLessThan(steele.f2_median);
  expect(steele.f2_median).toBeLessThan(steele.f3_median);
  // The new recording replaces the restored one and its report is open, with the speaker's pitch.
  await expect(libraryRows(page)).toHaveCount(1);
  await expect.poll(() => recordingFiles(page)).toHaveLength(1);
  expectSpeechMedian(await medianPitch(page));
  await expect(await reportNotices(page)).toHaveCount(0);
  await expect(page.locator('.va-trow').filter({ hasText: 'Philip Steele,' })).toHaveCount(1);
});
