import assert from 'node:assert/strict';
import test from 'node:test';
import { reportWords } from '../../web/app/application/report-words';
import type { AnalysisReport } from '../../web/app/application/contracts';
import {
  mostlyOutside,
  rowEdited,
  rowsWithin,
  rowWords,
  transcriptCaption,
  transcriptRows,
} from '../../web/app/studio/transcript-rows-logic';
import { makeTimeline } from './analysis-report-fixture';
import { makeRowWord } from './transcript-fixture';

const take = { full_text: '', model_name: 'small', vowel_formants: [] };
const band = { pitch: { low: 165, high: 255 } };
const seg = (text: string, start: number, end: number) => ({ text, start, end });

const rowsOf = (segments: Array<{ text: string; start: number; end: number }>) =>
  transcriptRows({
    transcript: { ...take, segments },
    timeline: makeTimeline(),
    targets: {},
  }).map((row) => row.words.map((w) => w.text).join(' '));

// `count` words of a quarter second each, back to back from 0 s, Whisper's leading space kept;
// `marks` puts text in place of word i.
function run(
  count: number,
  marks: Record<number, string> = {},
  pauses: Record<number, number> = {}
) {
  let t = 0;
  return Array.from({ length: count }, (_, i) => {
    const word = seg(' ' + (marks[i] ?? 'w' + i), t, t + 0.25);
    t += 0.25 + (pauses[i] ?? 0);
    return word;
  });
}

test('a row ends at a pause longer than 0.6 s', () => {
  // Pauses of 0.5 s and 0.75 s.
  assert.deepEqual(rowsOf([seg('a', 0, 0.5), seg('b', 1, 1.5), seg('c', 2.25, 2.5)]), ['a b', 'c']);
});

test('a row ends after a sentence end followed by a pause longer than 0.2 s', () => {
  assert.deepEqual(rowsOf([seg(' Stop.', 0, 0.5), seg(' Go', 0.75, 1)]), ['Stop.', 'Go']);
  assert.deepEqual(
    rowsOf([seg(' Stop.', 0, 0.5), seg(' Go', 0.625, 1)]),
    ['Stop. Go'],
    'a 0.125 s pause keeps the row'
  );
  assert.deepEqual(
    rowsOf([seg(' Stop?”', 0, 0.5), seg(' Go', 0.75, 1)]),
    ['Stop?”', 'Go'],
    'a closing quote after the mark'
  );
  assert.deepEqual(
    rowsOf([seg(' Wait,', 0, 0.5), seg(' go', 0.75, 1)]),
    ['Wait, go'],
    'a comma alone does not end a row'
  );
});

test('a row over 25 words splits at a sentence end before a comma', () => {
  // 30 words back to back (7.5 s): "end." is word 9, "and," word 19.
  const rows = rowsOf(run(30, { 9: 'end.', 19: 'and,' }));
  assert.deepEqual(
    rows.map((row) => row.split(' ').length),
    [10, 20]
  );
  assert.ok(rows[0].endsWith('end.'));
});

test('a row over 10 s splits at a clause mark before a longer pause', () => {
  // 12 words of 0.75 s with 0.25 s between them (11.75 s); a 0.5 s pause after word 2, "so," is word 7.
  let t = 0;
  const words = Array.from({ length: 12 }, (_, i) => {
    const word = seg(i === 7 ? ' so,' : ' w' + i, t, t + 0.75);
    t += 0.75 + (i === 2 ? 0.5 : 0.25);
    return word;
  });
  assert.deepEqual(
    rowsOf(words).map((row) => row.split(' ').length),
    [8, 4]
  );
});

test('without marks a long row splits at its longest pause that leaves three words each side', () => {
  // 30 words; a 0.5 s pause after word 1 would leave two words, so the 0.25 s pause after word 19 wins.
  assert.deepEqual(
    rowsOf(run(30, {}, { 1: 0.5, 19: 0.25 })).map((row) => row.split(' ').length),
    [20, 10]
  );
});

test('a long row of words back to back splits in the middle, again until each part fits', () => {
  assert.deepEqual(
    rowsOf(run(30)).map((row) => row.split(' ').length),
    [15, 15]
  );
  assert.deepEqual(
    rowsOf(run(60)).map((row) => row.split(' ').length),
    [15, 15, 15, 15]
  );
});

test('a phrase reads the share of its voiced frames inside the band and each word whether most of its own sat outside', () => {
  const contour: Array<[number, number | null]> = [
    [0, 200],
    [0.1, 200],
    [0.2, 150],
    [0.3, 140],
    [0.4, null],
    [0.5, 300],
    [0.6, 200],
  ];
  const [row] = transcriptRows({
    transcript: {
      ...take,
      segments: [seg('in', 0, 0.15), seg('under', 0.2, 0.35), seg('split', 0.5, 0.6)],
    },
    timeline: makeTimeline({ pitch_contour: contour }),
    targets: band,
  });
  // Six voiced frames, three inside.
  assert.equal(row.inBand, 0.5);
  assert.deepEqual(
    row.words.map((w) => w.outside),
    [false, true, false]
  );
});

test('without a band, or without voiced frames, the shares are null', () => {
  const report = {
    transcript: { ...take, segments: [seg('a', 0, 1)] },
    timeline: makeTimeline({ pitch_contour: [[0, 200]] }),
  };
  assert.equal(transcriptRows({ ...report, targets: {} })[0].inBand, null);
  assert.equal(transcriptRows({ ...report, targets: {} })[0].words[0].outside, null);
  const silent = transcriptRows({
    ...report,
    timeline: makeTimeline({ pitch_contour: [[5, 200]] }),
    targets: band,
  })[0];
  assert.equal(silent.inBand, null);
  assert.equal(silent.words[0].outside, null);
});

test('wordless stretches are rows of their own, in time order with the phrases, without a share', () => {
  const rows = transcriptRows({
    transcript: {
      ...take,
      segments: [seg('late', 10, 11)],
      non_speech_spans: [
        { start: 2, end: 4 },
        { start: 20, end: 22 },
      ],
    },
    timeline: makeTimeline({
      pitch_contour: [
        [3, 200],
        [10.5, 200],
      ],
    }),
    targets: band,
  });
  assert.deepEqual(
    rows.map((row) => [row.kind, row.start, row.inBand]),
    [
      ['no-words', 2, null],
      ['phrase', 10, 1],
      ['no-words', 20, null],
    ]
  );
});

test('the words come from the transcript, or from the timeline when the transcript has none', () => {
  const timeline = makeTimeline({ word_segments: [seg('aligned', 0, 1)] });
  assert.deepEqual(
    reportWords({ transcript: { ...take, segments: [seg('own', 0, 1)] }, timeline }),
    [{ text: 'own', start: 0, end: 1 }]
  );
  assert.deepEqual(reportWords({ transcript: { ...take, segments: [] }, timeline }), [
    { text: 'aligned', start: 0, end: 1 },
  ]);
  assert.deepEqual(reportWords({}), []);
});

test('the caption counts phrases and wordless parts and names bold words only when a word sat outside', () => {
  const phrase = (outside: boolean | null, changed = false) => ({
    kind: 'phrase' as const,
    start: 0,
    end: 1,
    inBand: 1,
    words: [makeRowWord({ outside, changed })],
  });
  const silent = { kind: 'no-words' as const, start: 2, end: 3, inBand: null, words: [] };
  assert.equal(transcriptCaption([phrase(false)]), '1 phrase.');
  assert.equal(
    transcriptCaption([phrase(false), phrase(true), silent, silent]),
    '2 phrases, plus 2 parts with no words. Bold words sat mostly outside your band.'
  );
  assert.equal(transcriptCaption([silent]), '1 part with no words.');
  assert.equal(transcriptCaption([phrase(null), silent]), '1 phrase, plus 1 part with no words.');
  assert.equal(
    transcriptCaption([phrase(true, true), phrase(false, true), phrase(false)]),
    '3 phrases. You edited 2. Bold words sat mostly outside your band.'
  );
});

test('when more than two thirds of the words with a verdict sat outside the band, no word is bold and the caption says most did', () => {
  // Four words of a quarter second, one frame each: 140 and 150 Hz under 165-255, 300 Hz over it, 200 Hz inside.
  const report = (
    contour: Array<[number, number | null]>,
    targets: NonNullable<AnalysisReport['targets']> = band
  ) => ({
    transcript: {
      ...take,
      segments: [
        seg('one', 0, 0.2),
        seg('two', 0.25, 0.45),
        seg('three', 0.5, 0.7),
        seg('four', 0.75, 0.95),
      ],
    },
    timeline: makeTimeline({ pitch_contour: contour }),
    targets,
  });
  // Three of four outside: 3/4 is more than 2/3.
  const most = transcriptRows(
    report([
      [0.1, 140],
      [0.35, 150],
      [0.6, 300],
      [0.85, 200],
    ])
  );
  assert.equal(mostlyOutside(most), true);
  assert.equal(transcriptCaption(most), '1 phrase. Most words sat outside your band.');
  // Two of three with a verdict outside, exactly two thirds; "four" has no voiced frame and no verdict.
  const twoThirds = transcriptRows(
    report([
      [0.1, 140],
      [0.35, 150],
      [0.6, 200],
      [0.85, null],
    ])
  );
  assert.deepEqual(
    twoThirds[0].words.map((word) => word.outside),
    [true, true, false, null]
  );
  assert.equal(mostlyOutside(twoThirds), false);
  assert.equal(transcriptCaption(twoThirds), '1 phrase. Bold words sat mostly outside your band.');
  // Without a band no word has a verdict: nothing is bold and the caption names neither.
  const unbanded = transcriptRows(
    report(
      [
        [0.1, 140],
        [0.35, 150],
        [0.6, 300],
        [0.85, 200],
      ],
      {}
    )
  );
  assert.equal(mostlyOutside(unbanded), false);
  assert.equal(transcriptCaption(unbanded), '1 phrase.');
});

test('a word Whisper gave under 0.5 probability reads as unsure, unless the person changed it or the probability is unknown', () => {
  const report = { transcript: { ...take, segments: [] }, timeline: makeTimeline(), targets: {} };
  const words = rowWords(report, [
    { text: 'moon', start: 0, end: 1, probability: 0.31 },
    { text: 'sure', start: 1, end: 2, probability: 0.5 },
    { text: 'fixed', start: 2, end: 3, probability: 0.2, changed: true },
    { text: 'unknown', start: 3, end: 4 },
    { text: 'null', start: 4, end: 5, probability: null },
  ]);
  assert.deepEqual(
    words.map((word) => [word.text, word.unsure]),
    [
      ['moon', true],
      ['sure', false],
      ['fixed', false],
      ['unknown', false],
      ['null', false],
    ]
  );
  const phrase = (unsure: boolean) => ({
    kind: 'phrase' as const,
    start: 0,
    end: 1,
    inBand: 0.5,
    words: [
      makeRowWord({ end: 0.5, outside: true, unsure }),
      makeRowWord({ text: 'v', start: 0.5, outside: false }),
    ],
  });
  assert.equal(
    transcriptCaption([phrase(false)]),
    '1 phrase. Bold words sat mostly outside your band.'
  );
  assert.equal(
    transcriptCaption([phrase(false), phrase(true)]),
    '2 phrases. Bold words sat mostly outside your band. Wavy underlines mark words Whisper was unsure of.'
  );
});

test("edited words take the place of the report's, and a wordless stretch they fill becomes their phrase", () => {
  const report = {
    transcript: {
      ...take,
      segments: [seg('Hi', 0, 0.5)],
      non_speech_spans: [
        { start: 2, end: 4 },
        { start: 6, end: 8 },
      ],
    },
    timeline: makeTimeline(),
    targets: {},
  };
  const rows = transcriptRows(report, [
    { text: 'Hello', start: 0, end: 0.5, changed: true },
    { text: 'la', start: 2, end: 3, changed: true },
    { text: 'la', start: 3, end: 4, changed: true },
  ]);
  assert.deepEqual(
    rows.map((row) => [row.kind, row.start, row.end, row.words.map((w) => w.text), rowEdited(row)]),
    [
      ['phrase', 0, 0.5, ['Hello'], true],
      ['phrase', 2, 4, ['la', 'la'], true],
      ['no-words', 6, 8, [], false],
    ]
  );
  // A phrase that only touches a wordless stretch leaves it standing.
  assert.equal(
    transcriptRows(report, [seg('Hi', 1, 2)]).filter((row) => row.kind === 'no-words').length,
    2
  );
});

test('a phone shows the first rows that count to at most six, a "No words" row counting as half', () => {
  const silent = { kind: 'no-words' as const, start: 0, end: 1, inBand: null, words: [] };
  const phrase = { kind: 'phrase' as const, start: 0, end: 1, inBand: null, words: [] };
  // Three "No words" rows count 1.5 and four rows with words 4, 5.5 in all; a fifth would make 6.5.
  assert.equal(rowsWithin([silent, silent, silent, ...Array(6).fill(phrase)], 6), 7);
  assert.equal(rowsWithin(Array(8).fill(phrase), 6), 6);
  // A "No words" row after 5.5 still fits: 6.
  assert.equal(rowsWithin([silent, ...Array(5).fill(phrase), silent, phrase], 6), 7);
  assert.equal(rowsWithin([silent, silent], 6), 2);
});

test('a word Whisper wrote without a leading space joins the word before it, and no row ends between them', () => {
  const report = { transcript: { ...take, segments: [] }, timeline: makeTimeline(), targets: {} };
  const words = rowWords(report, [
    { text: ' P', start: 0.6, end: 0.8 },
    { text: '.D.,', start: 0.8, end: 1.2, joins_previous: true },
    { text: ' was', start: 1.3, end: 1.5 },
  ]);
  assert.deepEqual(
    words.map((word) => [word.text, word.joins_previous]),
    [
      ['P', false],
      ['.D.,', true],
      ['was', false],
    ]
  );
  // A 0.8 s pause would end the row, but not before a word that joins the one before it.
  const rows = transcriptRows({
    transcript: {
      ...take,
      segments: [
        seg('P', 0, 0.2),
        { ...seg('.D.,', 1, 1.2), joins_previous: true },
        seg('was', 2, 2.2),
      ],
    },
    timeline: makeTimeline(),
    targets: {},
  });
  assert.deepEqual(
    rows.map((row) => row.words.map((word) => word.text)),
    [['P', '.D.,'], ['was']]
  );
});
