import assert from 'node:assert/strict';
import test from 'node:test';
import { PHRASE_GAP_SECONDS, reportWords, rowEdited, transcriptCaption, transcriptRows } from '../../web/app/studio/transcript-rows-logic';

const take = { full_text: '', model_name: 'small', vowel_formants: [] };
const band = { pitch: { low: 165, high: 255 } };
const seg = (text: string, start: number, end: number) => ({ text, start, end });

test('words split into phrases at a gap longer than a second', () => {
  const rows = transcriptRows({
    transcript: { ...take, segments: [seg('a', 0, 0.5), seg('b', 1.5, 2), seg('c', 3.01, 3.5)] },
    timeline: { pitch_contour: [] }, targets: {},
  });
  assert.equal(PHRASE_GAP_SECONDS, 1);
  assert.deepEqual(rows.map(row => [row.start, row.end, row.words.map(w => w.text)]), [[0, 2, ['a', 'b']], [3.01, 3.5, ['c']]]);
});

test('a phrase reads the share of its voiced frames inside the band and each word whether most of its own sat outside', () => {
  const contour: Array<[number, number | null]> = [[0, 200], [0.1, 200], [0.2, 150], [0.3, 140], [0.4, null], [0.5, 300], [0.6, 200]];
  const [row] = transcriptRows({
    transcript: { ...take, segments: [seg('in', 0, 0.15), seg('under', 0.2, 0.35), seg('split', 0.5, 0.6)] },
    timeline: { pitch_contour: contour }, targets: band,
  });
  // Six voiced frames, three inside.
  assert.equal(row.inBand, 0.5);
  assert.deepEqual(row.words.map(w => w.outside), [false, true, false]);
});

test('without a band, or without voiced frames, the shares are null', () => {
  const report = { transcript: { ...take, segments: [seg('a', 0, 1)] }, timeline: { pitch_contour: [[0, 200]] as Array<[number, number | null]> } };
  assert.equal(transcriptRows({ ...report, targets: {} })[0].inBand, null);
  assert.equal(transcriptRows({ ...report, targets: {} })[0].words[0].outside, null);
  const silent = transcriptRows({ ...report, timeline: { pitch_contour: [[5, 200]] }, targets: band })[0];
  assert.equal(silent.inBand, null);
  assert.equal(silent.words[0].outside, null);
});

test('wordless stretches are rows of their own, in time order with the phrases, without a share', () => {
  const rows = transcriptRows({
    transcript: { ...take, segments: [seg('late', 10, 11)], non_speech_spans: [{ start: 2, end: 4 }, { start: 20, end: 22 }] },
    timeline: { pitch_contour: [[3, 200], [10.5, 200]] }, targets: band,
  });
  assert.deepEqual(rows.map(row => [row.kind, row.start, row.inBand]), [['no-words', 2, null], ['phrase', 10, 1], ['no-words', 20, null]]);
});

test('the words come from the transcript, or from the timeline when the transcript has none', () => {
  const aligned = [seg('aligned', 0, 1)];
  assert.deepEqual(reportWords({ transcript: { ...take, segments: [seg('own', 0, 1)] }, timeline: { word_segments: aligned } }), [seg('own', 0, 1)]);
  assert.deepEqual(reportWords({ transcript: { ...take, segments: [] }, timeline: { word_segments: aligned } }), aligned);
  assert.deepEqual(reportWords({}), []);
});

test('the caption counts phrases and wordless parts and names bold words only when a word sat outside', () => {
  const phrase = (outside: boolean | null, changed = false) => ({ kind: 'phrase' as const, start: 0, end: 1, inBand: 1, words: [{ text: 'w', start: 0, end: 1, outside, changed }] });
  const silent = { kind: 'no-words' as const, start: 2, end: 3, inBand: null, words: [] };
  assert.equal(transcriptCaption([phrase(false)]), '1 phrase.');
  assert.equal(transcriptCaption([phrase(false), phrase(true), silent, silent]), '2 phrases, plus 2 parts with no words. Bold words sat mostly outside your band.');
  assert.equal(transcriptCaption([silent]), '1 part with no words.');
  assert.equal(transcriptCaption([phrase(null), silent]), '1 phrase, plus 1 part with no words.');
  assert.equal(transcriptCaption([phrase(true, true), phrase(false, true), phrase(false)]),
    '3 phrases. You edited 2. Bold words sat mostly outside your band.');
});

test('edited words take the place of the report\'s, and a wordless stretch they fill becomes their phrase', () => {
  const report = {
    transcript: { ...take, segments: [seg('Hi', 0, 0.5)], non_speech_spans: [{ start: 2, end: 4 }, { start: 6, end: 8 }] },
    timeline: { pitch_contour: [] }, targets: {},
  };
  const rows = transcriptRows(report, [
    { text: 'Hello', start: 0, end: 0.5, changed: true },
    { text: 'la', start: 2, end: 3, changed: true },
    { text: 'la', start: 3, end: 4, changed: true },
  ]);
  assert.deepEqual(rows.map(row => [row.kind, row.start, row.end, row.words.map(w => w.text), rowEdited(row)]), [
    ['phrase', 0, 0.5, ['Hello'], true],
    ['phrase', 2, 4, ['la', 'la'], true],
    ['no-words', 6, 8, [], false],
  ]);
  // A phrase that only touches a wordless stretch leaves it standing.
  assert.equal(transcriptRows(report, [seg('Hi', 1, 2)]).filter(row => row.kind === 'no-words').length, 2);
});
