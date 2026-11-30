// jsdom cases for correcting the reading's words as the reading opens, closes and re-analyzes,
// driven through the booted shell: an open row saves once when the reading gives way to another,
// and a re-analysis that does not start leaves the words editable. studio_transcript_edit.mjs
// covers the rows on their own; studio_app_states.mjs has the reading's other states.
//
// Usage: node studio_reading_edits.mjs <case>   (prints "OK" on success)

import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import { RESULT, sessionPayload } from './studio_app_fixture.mjs';
import {
  FakeServer,
  TWO,
  boot,
  drain,
  notices,
  openSessions,
  operationError,
  runCase,
  setHash,
} from './studio_app_harness.mjs';

exitOnUnhandledRejection();

const WORDS = [
  { text: 'Hi', start: 0.5, end: 0.9 },
  { text: 'there', start: 1.0, end: 1.4 },
];
const WORDED = {
  ...RESULT,
  transcript: { full_text: 'Hi there', model_name: 'small', vowel_formants: [], segments: WORDS },
};
const STORED = {
  schema: 1,
  edited_at: '2026-11-01T10:00:00+00:00',
  consumed_by: null,
  whisper_words: WORDS,
  words: [
    { ...WORDS[0], text: 'Hello', changed: true },
    { ...WORDS[1], changed: false },
  ],
};

// Both recordings have words and audio; `extra` answers first.
async function bootWorded(extra = async () => undefined) {
  const server = new FakeServer(TWO);
  server.handlers.push(extra, async (method, path) => {
    const one = path.match(/^\/api\/v1\/sessions\/(s[12])(\/audio|\/transcript)?$/);
    if (!one) return undefined;
    if (method === 'GET' && !one[2])
      return jsonResponse({ ...sessionPayload(one[1]), has_audio: true, result: WORDED });
    if (method === 'HEAD' && one[2] === '/audio') return new Response(null, { status: 200 });
    if (method === 'PUT' && one[2] === '/transcript') return jsonResponse(STORED);
    return undefined;
  });
  const { window, doc } = await boot(server);
  await setHash(window, 'recordings/s1');
  return { server, window, doc };
}

const rowWords = (doc) => doc.querySelector('#transcript-card .va-trow__words');
const input = (doc) => doc.querySelector('#transcript-card .va-trow__input');
const putWords = (server, id) =>
  server
    .bodies('PUT', `/api/v1/sessions/${id}/transcript`)
    .map((body) => body.words.map((word) => word.text));

// A row is open with typed words when the URL changes to a comparison with no blur first, as
// keyboard Back does; then another recording opens. The typed words were saved once and the
// other recording's reading opens.
async function openRowSavedWhenTheReadingGoes() {
  const { server, window, doc } = await bootWorded();
  rowWords(doc).click();
  await drain();
  assert.strictEqual(input(doc).value, 'Hi there', 'the row opens');
  input(doc).value = 'Hello there';

  await setHash(window, 'recordings/s1/vs/s2');
  await setHash(window, 'recordings/s2');
  assert.deepStrictEqual(openSessions(doc), ['s2'], "the other recording's reading opens");
  assert.strictEqual(input(doc), null);
  assert.strictEqual(rowWords(doc).textContent, 'Hi there');
  assert.deepStrictEqual(
    putWords(server, 's1'),
    [['Hello', 'there']],
    'the typed words were saved once'
  );
}

// The re-analysis request fails: the problem shows and the words are editable again, with
// "Re-analyze with your words" offered for the stored edit.
async function failedRerunLeavesWordsEditable() {
  const { server, doc } = await bootWorded(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/sessions/s1/jobs')
      return operationError(500, 'INTERNAL', 'Server unavailable');
    return undefined;
  });
  rowWords(doc).click();
  await drain();
  input(doc).value = 'Hello there';
  input(doc).dispatchEvent(
    new doc.defaultView.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })
  );
  await drain();
  const rerun = () =>
    [...doc.querySelectorAll('#transcript-card .va-section-header__controls button')].find(
      (b) => !b.hidden && b.textContent === 'Re-analyze with your words'
    );
  rerun().click();
  await drain();
  assert.strictEqual(server.count('POST', '/api/v1/sessions/s1/jobs'), 1);
  assert.ok(
    notices(doc).some((n) => n[1] === "Couldn't re-analyze s1"),
    JSON.stringify(notices(doc))
  );
  assert.strictEqual(rowWords(doc).getAttribute('tabindex'), '0', 'the words are editable again');
  assert.ok(rerun(), 'Re-analyze with your words shows again');
}

const CASES = {
  'open-row-saved-when-the-reading-goes': openRowSavedWhenTheReadingGoes,
  'failed-rerun-leaves-words-editable': failedRerunLeavesWordsEditable,
};

runCase(CASES, process.argv[2]);
