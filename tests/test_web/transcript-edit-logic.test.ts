import assert from 'node:assert/strict';
import test from 'node:test';
import { hasEdit, lineOf, originalWords, rowReaches, transcriptBody, typedWords } from '../../web/app/studio/transcript-edit-logic';

const word = (text: string, start: number, end: number) => ({ text, start, end });

test('a row\'s box splits into words at any run of whitespace', () => {
  assert.deepEqual(typedWords('  When the\n sunlight\tstrikes  '), ['When', 'the', 'sunlight', 'strikes']);
  assert.deepEqual(typedWords('   '), []);
  assert.equal(lineOf([{ text: 'We' }, { text: 'will' }]), 'We will');
});

test('Done sends every row\'s words in order, the open row\'s typed words in place of its own, each with its row\'s span', () => {
  const rows = [
    { start: 1, end: 2, words: [word('Why', 1, 1.4), word('not?', 1.5, 2)] },
    { start: 30, end: 48, words: [] },
    { start: 60, end: 61, words: [word('Moon.', 60, 61)] },
  ];
  assert.deepEqual(transcriptBody(rows, 1, 'la la'), [
    { text: 'Why', start: 1, end: 2 }, { text: 'not?', start: 1, end: 2 },
    { text: 'la', start: 30, end: 48 }, { text: 'la', start: 30, end: 48 },
    { text: 'Moon.', start: 60, end: 61 },
  ]);
  // An emptied row drops its words.
  assert.deepEqual(transcriptBody(rows, 0, ''), [{ text: 'Moon.', start: 60, end: 61 }]);
});

test('Whisper\'s words in a row are the ones whose middle falls inside the row\'s span', () => {
  const whisper = [word('the', 0.9, 1.3), word('raindrops', 1.2, 1.6), word('air', 1.9, 2.5)];
  // Middles 1.1, 1.4 and 2.2 against 1.0–2.0.
  assert.deepEqual(originalWords(whisper, { start: 1, end: 2 }).map(w => w.text), ['the', 'raindrops']);
});

test('an edit differs from Whisper\'s words once a word changed, was added or was deleted', () => {
  const whisper = [word('a', 0, 1), word('b', 1, 2)];
  assert.equal(hasEdit(null), false);
  assert.equal(hasEdit({ whisper_words: whisper, words: [{ changed: false }, { changed: false }] }), false);
  assert.equal(hasEdit({ whisper_words: whisper, words: [{ changed: false }, { changed: true }] }), true);
  assert.equal(hasEdit({ whisper_words: whisper, words: [{ changed: false }] }), true);
});

test('a row reaches from the middle of the gap before it to the middle of the gap after it', () => {
  // "Hi there" 1.0–1.9, a "No words" row 30.42–47.98, "Moon." 124.9–126.3:
  // (1.9 + 30.42) / 2 = 16.16 and (47.98 + 124.9) / 2 = 86.44.
  const reaches = rowReaches([{ start: 1.0, end: 1.9 }, { start: 30.42, end: 47.98 }, { start: 124.9, end: 126.3 }]);
  assert.deepEqual(reaches.map(r => [r.start, Number(r.end.toFixed(2))]), [[-Infinity, 16.16], [16.16, 86.44], [86.44, Infinity]]);
  // "there" (1.5–1.9) deleted: the first row ends at 1.4, and the word's middle, 1.7, is still in its reach.
  const [first] = rowReaches([{ start: 1.0, end: 1.4 }, { start: 30.42, end: 47.98 }]);
  assert.deepEqual(originalWords([{ text: 'Hi', start: 1.0, end: 1.4 }, { text: 'there', start: 1.5, end: 1.9 }], first).map(w => w.text), ['Hi', 'there']);
});
