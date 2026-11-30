import assert from 'node:assert/strict';
import test from 'node:test';
import * as V from '../../web/app/studio/timeline-view';
import type { TranscriptRow } from '../../web/app/studio/transcript-rows-logic';
import { makeRowWord } from './transcript-fixture';

const clock = (s: number) => Math.floor(s / 60) + ':' + String(Math.round(s) % 60).padStart(2, '0');
const rows: TranscriptRow[] = [
  {
    kind: 'phrase',
    start: 0.5,
    end: 2,
    inBand: 1,
    words: [
      makeRowWord({ text: 'the', start: 0.5, end: 1, outside: false }),
      makeRowWord({ text: 'harbour', start: 1.2, end: 2, outside: false }),
    ],
  },
  { kind: 'no-words', start: 3, end: 6, words: [], inBand: null },
  {
    kind: 'phrase',
    start: 227,
    end: 232.4,
    inBand: 0.4,
    words: [makeRowWord({ text: 'Why', start: 227, end: 227.6, outside: false })],
  },
];

test('the Phrase shortcut is a 12 s span and Full the whole recording', () => {
  assert.equal(V.spanFor('phrase', 340), 12);
  assert.equal(V.spanFor('full', 340), 340);
  assert.equal(V.spanFor('phrase', 5), 5, 'a short recording shows whole at Phrase');
  assert.equal(V.spanFor('phrase', 340, true), 4, "a phone's docked timeline shows 4 s at Phrase");
  assert.equal(V.spanFor('phrase', 3, true), 3);
  assert.equal(V.spanFor('full', 340, true), 340);
});

test('− widens and + narrows the span by 1.5, clamped between 4 s and the recording', () => {
  assert.equal(V.zoomSpan(12, 1, 340), 8);
  assert.equal(V.zoomSpan(12, -1, 340), 18);
  assert.equal(V.zoomSpan(5, 1, 340), 4);
  assert.equal(V.zoomSpan(300, -1, 340), 340);
  assert.equal(V.zoomSpan(3, 1, 3), 3, 'a 3 s recording never zooms past itself');
});

test('Phrase shows the row being played, the next row in a gap, the last after the end', () => {
  assert.equal(V.shownRow(rows, 1.5), rows[0]);
  assert.equal(V.shownRow(rows, 0), rows[0], 'before the first row: the first row');
  assert.equal(V.shownRow(rows, 2.3), rows[0], 'within half a second of its end the row stays');
  assert.equal(V.shownRow(rows, 2.8), rows[1], 'past that, in the gap, the next row');
  assert.equal(V.shownRow(rows, 100), rows[2]);
  assert.equal(V.shownRow(rows, 300), rows[2], 'after the last row: the last row');
  assert.equal(V.shownRow([], 5), null);
});

test('the Phrase view fits the row with half a second each side, at least 4 s, inside the take', () => {
  // 227–232.4 → 226.5–232.9
  const view = V.fitView(rows, 230, 340);
  assert.ok(
    Math.abs(view.start - 226.5) < 1e-9 && Math.abs(view.end - 232.9) < 1e-9,
    JSON.stringify(view)
  );
  assert.deepEqual(
    V.fitView(rows, 4, 340),
    { start: 2.5, end: 6.5 },
    'a 3 s row widens to 4 s about its middle'
  );
  assert.deepEqual(
    V.fitView(rows, 0, 340),
    { start: 0, end: 4 },
    'a row near the start is shifted inside the take'
  );
  assert.deepEqual(
    V.fitView(rows, 1, 3),
    { start: 0, end: 3 },
    'a take shorter than 4 s shows whole'
  );
});

test('a row too long to fit shows 12 s around the playhead, kept inside the row', () => {
  const long: TranscriptRow[] = [
    {
      kind: 'phrase',
      start: 10,
      end: 70,
      inBand: null,
      words: [makeRowWord({ text: 'so', start: 10, end: 10.4, outside: false })],
    },
  ];
  assert.deepEqual(V.fitView(long, 40, 340), { start: 34, end: 46 });
  assert.deepEqual(
    V.fitView(long, 10, 340),
    { start: 9.5, end: 21.5 },
    'at its start the view begins at the pad'
  );
  assert.deepEqual(
    V.fitView(long, 70, 340),
    { start: 58.5, end: 70.5 },
    'at its end the view ends at the pad'
  );
});

test('without rows the Phrase view is 12 s around the playhead', () => {
  assert.deepEqual(V.fitView([], 60, 120), { start: 54, end: 66 });
});

test('the view keeps the playhead centered and clamps at both ends', () => {
  assert.deepEqual(V.viewFor(60, 12, 120), { start: 54, end: 66 });
  assert.deepEqual(V.viewFor(0, 12, 120), { start: 0, end: 12 });
  assert.deepEqual(V.viewFor(120, 12, 120), { start: 108, end: 120 });
  assert.deepEqual(
    V.viewFor(2, 12, 5),
    { start: 0, end: 5 },
    'a span past the recording shows it whole'
  );
  assert.deepEqual(V.viewFor(0, 12, 0), { start: 0, end: 0 });
});

test("the phone's window shows a take that opens on silence from its first row, then follows the playhead", () => {
  const late: TranscriptRow[] = [
    { kind: 'no-words', start: 30, end: 48, words: [], inBand: null },
    rows[2],
  ];
  // Before the first row: the window 29.5-33.5 s, the row's start half a second in.
  assert.equal(V.compactCenter(late, 0, 4), 31.5);
  assert.deepEqual(V.viewFor(V.compactCenter(late, 0, 4), 4, 340), { start: 29.5, end: 33.5 });
  assert.equal(V.compactCenter(late, 31, 4), 31.5);
  // From 31.5 s on, the playhead is the center.
  assert.equal(V.compactCenter(late, 32, 4), 32);
  assert.equal(V.compactCenter(late, 230, 4), 230);
  assert.equal(V.compactCenter([], 0, 4), 0);
});

test('phrases are numbered among the phrase rows; a no-words stretch has no number', () => {
  assert.equal(V.phraseAt(rows, 1.5)?.index, 1);
  assert.equal(V.phraseAt(rows, 230)?.index, 2, 'the no-words row between them takes no number');
  assert.equal(V.phraseAt(rows, 4), null);
  assert.equal(V.phraseAt(rows, 100), null);
});

test('a fitted caption names the row in view, numbered among the phrases', () => {
  assert.equal(
    V.caption(rows, 230, { start: 226.5, end: 232.9 }, 340, clock, false, true),
    'Phrase 2, 3:47 to 3:52'
  );
  assert.equal(
    V.caption(rows, 4, { start: 2.5, end: 6.5 }, 340, clock, false, true),
    'No words, 0:03 to 0:06'
  );
  assert.equal(
    V.caption(rows, 100, { start: 226.5, end: 232.9 }, 340, clock, false, true),
    'Phrase 2, 3:47 to 3:52',
    'in a gap: the next phrase'
  );
});

test('the caption names the phrase under the playhead, else the window, else the whole take', () => {
  assert.equal(
    V.caption(rows, 230, { start: 224, end: 236 }, 340, clock),
    'Phrase 2, 3:47 to 3:52'
  );
  assert.equal(V.caption(rows, 100, { start: 94, end: 106 }, 340, clock), '1:34 to 1:46');
  assert.equal(V.caption(rows, 230, { start: 0, end: 340 }, 340, clock), 'Whole recording, 5:40');
  assert.equal(
    V.caption(rows, 230, { start: 224, end: 236 }, 340, clock, true),
    '3:44 to 3:56',
    'the short form names the window'
  );
});

test('a caption names one time for a row inside one second', () => {
  const short: TranscriptRow[] = [
    {
      kind: 'phrase',
      start: 9.1,
      end: 9.4,
      inBand: 1,
      words: [makeRowWord({ text: 'Nevertheless,', start: 9.1, end: 9.4, outside: false })],
    },
  ];
  assert.equal(V.caption(short, 9.2, { start: 7.25, end: 11.25 }, 340, clock), 'Phrase 1, 0:09');
});

test('the readout time shows tenths', () => {
  assert.equal(V.clockTenths(227.44), '3:47.4');
  assert.equal(V.clockTenths(0), '0:00.0');
  assert.equal(V.clockTenths(59.97), '1:00.0');
});

test('the contour value at a time is the nearest voiced frame within a tenth of a second', () => {
  const series: Array<[number, number | null]> = [
    [1.0, 180],
    [1.05, null],
    [1.1, 190],
    [1.5, 200],
  ];
  assert.equal(V.valueAt(series, 1.11), 190);
  assert.equal(V.valueAt(series, 1.04), 180, 'a null frame is skipped for the nearest voiced one');
  assert.equal(V.valueAt(series, 1.3), null, 'nothing within the window');
  assert.equal(V.valueAt([], 1), null);
});

test('the readout reads the word, the pitch against the band and the resonance in its unit', () => {
  const pitch: Array<[number, number | null]> = [[227.4, 172]];
  const resonance: Array<[number, number | null]> = [[227.4, 1319]];
  const read = V.readoutAt(
    227.44,
    rows,
    pitch,
    resonance,
    { low: 165, high: 255 },
    (hz) => Math.round(hz) + ' Hz'
  );
  assert.deepEqual(read, {
    time: '3:47.4',
    word: 'Why',
    pitch: { text: '172 Hz', status: 'inside your band', state: 'in' },
    resonance: '1319 Hz',
  });
  const low = V.readoutAt(
    227.44,
    rows,
    [[227.4, 143]],
    [],
    { low: 165, high: 255 },
    (hz) => hz + ' Hz'
  );
  assert.deepEqual(low.pitch, { text: '143 Hz', status: '22 Hz under your band', state: 'out' });
  assert.equal(low.resonance, null);
  const unbanded = V.readoutAt(4, rows, [[4, 143]], [], null, (hz) => hz + ' Hz');
  assert.deepEqual(unbanded, {
    time: '0:04.0',
    word: null,
    pitch: { text: '143 Hz', status: null, state: 'none' },
    resonance: null,
  });
  assert.equal(
    V.readoutAt(100, rows, [], [], null, (hz) => hz + ' Hz').pitch,
    null,
    'silence has no pitch line'
  );
});

test('laneDomain: the band plus one band width each side, or the values drawn plus a tenth', () => {
  assert.deepStrictEqual(V.laneDomain({ low: 165, high: 255 }, [120, 300]), { min: 75, max: 345 });
  assert.deepStrictEqual(V.laneDomain({ low: 1175, high: 1300 }, [880, 1550]), {
    min: 1050,
    max: 1425,
  });
  assert.deepStrictEqual(V.laneDomain(null, [880, 1550]), { min: 813, max: 1617 });
  assert.deepStrictEqual(V.laneDomain(null, [1000, 1000]), { min: 999, max: 1001 });
  assert.strictEqual(V.laneDomain(null, []), null);
  // A cm band is a low..high pair like any other (14.89 cm is the longer tract).
  const cm = V.laneDomain({ low: 13.46, high: 14.89 }, [12, 18]);
  assert.ok(Math.abs(cm!.min - 12.03) < 1e-9 && Math.abs(cm!.max - 16.32) < 1e-9);
});
