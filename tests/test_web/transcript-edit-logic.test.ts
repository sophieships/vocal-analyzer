import assert from 'node:assert/strict';
import test from 'node:test';
import {
  analysisStale,
  editedWords,
  hasEdit,
  lineOf,
  originalWords,
  rowReaches,
  transcriptBody,
  typedWords,
} from '../../web/app/studio/transcript-edit-logic';

const word = (text: string, start: number, end: number) => ({ text, start, end });

test('a row being corrected splits into words at any run of whitespace', () => {
  assert.deepEqual(typedWords('  When the\n sunlight\tstrikes  '), [
    'When',
    'the',
    'sunlight',
    'strikes',
  ]);
  assert.deepEqual(typedWords('   '), []);
  assert.equal(lineOf([{ text: 'We' }, { text: 'will' }]), 'We will');
});

test("a save sends every row's words in order, the typed rows' words in place of their own, each with its row's span", () => {
  const rows = [
    { start: 1, end: 2, words: [word('Why', 1, 1.4), word('not?', 1.5, 2)] },
    { start: 30, end: 48, words: [] },
    { start: 60, end: 61, words: [word('Moon.', 60, 61)] },
  ];
  assert.deepEqual(
    transcriptBody(
      rows,
      new Map([
        [1, 'la la'],
        [2, 'Noon.'],
      ])
    ),
    [
      { text: 'Why', start: 1, end: 2 },
      { text: 'not?', start: 1, end: 2 },
      { text: 'la', start: 30, end: 48 },
      { text: 'la', start: 30, end: 48 },
      { text: 'Noon.', start: 60, end: 61 },
    ]
  );
  // An emptied row drops its words.
  assert.deepEqual(transcriptBody(rows, new Map([[0, '']])), [
    { text: 'Moon.', start: 60, end: 61 },
  ]);
});

test('a word that joins the word before it follows it with no space, in the line and in a save', () => {
  const words = [
    word('My', 0, 0.2),
    word('P', 0.3, 0.5),
    { ...word('.D.,', 0.5, 0.9), joins_previous: true },
  ];
  assert.equal(lineOf(words), 'My P.D.,');
  assert.deepEqual(transcriptBody([{ start: 0, end: 0.9, words }], new Map()), [
    { text: 'My', start: 0, end: 0.9 },
    { text: 'P.D.,', start: 0, end: 0.9 },
  ]);
});

test("Whisper's words in a row are the ones whose middle falls inside the row's span", () => {
  const whisper = [word('the', 0.9, 1.3), word('raindrops', 1.2, 1.6), word('air', 1.9, 2.5)];
  // Middles 1.1, 1.4 and 2.2 against 1.0–2.0.
  assert.deepEqual(
    originalWords(whisper, { start: 1, end: 2 }).map((w) => w.text),
    ['the', 'raindrops']
  );
});

test("an edit differs from Whisper's words once a word changed, was added or was deleted", () => {
  const whisper = [word('a', 0, 1), word('b', 1, 2)];
  assert.equal(hasEdit(null), false);
  assert.equal(
    hasEdit({ whisper_words: whisper, words: [{ changed: false }, { changed: false }] }),
    false
  );
  assert.equal(
    hasEdit({ whisper_words: whisper, words: [{ changed: false }, { changed: true }] }),
    true
  );
  assert.equal(hasEdit({ whisper_words: whisper, words: [{ changed: false }] }), true);
});

test('a row reaches from the middle of the gap before it to the middle of the gap after it', () => {
  // "Hi there" 1.0–1.9, a "No words" row 30.42–47.98, "Moon." 124.9–126.3:
  // (1.9 + 30.42) / 2 = 16.16 and (47.98 + 124.9) / 2 = 86.44.
  const reaches = rowReaches([
    { start: 1.0, end: 1.9 },
    { start: 30.42, end: 47.98 },
    { start: 124.9, end: 126.3 },
  ]);
  assert.deepEqual(
    reaches.map((r) => [r.start, Number(r.end.toFixed(2))]),
    [
      [-Infinity, 16.16],
      [16.16, 86.44],
      [86.44, Infinity],
    ]
  );
  // "there" (1.5–1.9) deleted: the first row ends at 1.4, and the word's middle, 1.7, is still in its reach.
  const [first] = rowReaches([
    { start: 1.0, end: 1.4 },
    { start: 30.42, end: 47.98 },
  ]);
  assert.deepEqual(
    originalWords(
      [
        { text: 'Hi', start: 1.0, end: 1.4 },
        { text: 'there', start: 1.5, end: 1.9 },
      ],
      first
    ).map((w) => w.text),
    ['Hi', 'there']
  );
});

test("the saved words differ from the analysis's until a re-analysis uses them, and again once edited after it", () => {
  const whisper = [word('a', 0, 1), word('b', 1, 2)];
  const changed = [{ changed: false }, { changed: true }];
  const at = '2026-11-02T10:00:00+00:00';
  // Before any re-analysis with them: stale once they differ from Whisper's.
  assert.equal(analysisStale(null), false);
  assert.equal(
    analysisStale({
      whisper_words: whisper,
      words: [{ changed: false }, { changed: false }],
      edited_at: at,
      consumed_by: null,
    }),
    false
  );
  assert.equal(
    analysisStale({ whisper_words: whisper, words: changed, edited_at: at, consumed_by: null }),
    true
  );
  // The re-analysis at 10:05 used the words saved at 10:00; a save at 10:07 is newer.
  const consumed_by = { at: '2026-11-02T10:05:00+00:00' };
  assert.equal(
    analysisStale({ whisper_words: whisper, words: changed, edited_at: at, consumed_by }),
    false
  );
  assert.equal(
    analysisStale({
      whisper_words: whisper,
      words: changed,
      edited_at: '2026-11-02T10:07:00+00:00',
      consumed_by,
    }),
    true
  );
});

test("a word the person left as Whisper wrote it carries Whisper's probability, found by its text and times", () => {
  const whisper_words = [
    { text: ' Hi', start: 1, end: 1.4, probability: 0.3 },
    { text: ' there', start: 1.5, end: 1.9, probability: 0.42 },
    { text: ' moon', start: 2, end: 2.5 },
  ];
  const words = [
    { text: 'Hello', start: 1, end: 1.4, changed: true },
    { text: 'there', start: 1.5, end: 1.9, changed: false },
    { text: 'moon', start: 2, end: 2.5, changed: false },
  ];
  assert.deepEqual(editedWords({ words, whisper_words }), [
    { text: 'Hello', start: 1, end: 1.4, changed: true },
    { text: 'there', start: 1.5, end: 1.9, changed: false, probability: 0.42 },
    { text: 'moon', start: 2, end: 2.5, changed: false },
  ]);
});
