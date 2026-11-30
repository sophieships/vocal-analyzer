import assert from 'node:assert/strict';
import test from 'node:test';
import { canvasHeight, unitLayout, windowHeight } from '../../web/app/studio/reading-unit-logic';

// Rows are 56 px with 4 px between them; a window with more rows to follow shows the gap before
// the next and, cut, half of it.
test('the rows window holds its rows and half of the next when more follow', () => {
  assert.equal(windowHeight(7, 46), 7 * 56 + 6 * 4 + 4 + 28);
  assert.equal(windowHeight(7, 46, false), 7 * 56 + 6 * 4 + 4, 'without the half row');
  assert.equal(windowHeight(7, 7), 7 * 56 + 6 * 4, 'no cut row when every row shows');
  assert.equal(windowHeight(4, 3), 3 * 56 + 2 * 4, 'a short transcript shows all its rows');
  assert.equal(windowHeight(5, 0), 0);
  // Measured rows: a phrase on two lines makes a 64 px row, which the window shows whole, and
  // eight such rows fill the window's 448 px, seven rows and half the eighth.
  assert.equal(windowHeight(7, 1, true, 64), 64);
  assert.equal(windowHeight(7, 8, true, 8 * 64 + 7 * 4), 448);
});

// The canvas: the first lane's name (20, none when compact), the lanes and the gaps after each,
// the words lane (28) and the axis (22).
test('the canvas stacks the label, the lanes with their gaps, the words lane and the axis', () => {
  assert.equal(canvasHeight({ pitch: 100, resonance: 80, gap: 10, compact: false }), 270);
  assert.equal(canvasHeight({ pitch: 100, resonance: 80, gap: 10, compact: true }), 250);
  // Without a transcript: no words lane and no gap before it, 20 + 100 + 10 + 80 + 22.
  assert.equal(canvasHeight({ pitch: 100, resonance: 80, gap: 10, compact: false }, false), 232);
});

test("without a transcript the words lane's room goes to the lanes", () => {
  // No rows window and a canvas of 20 + 36 + 22 = 78 px besides the lanes: 800 - 300 - 78 = 422 px
  // of lanes, more than 1.4 times the full 260, so 210 and 154.
  assert.deepEqual(unitLayout({ height: 800, chrome: 300, rowCount: 0 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 210, resonance: 154, gap: 36, compact: false },
  });
  // 630 - 300 - 42 (the canvas with no gap) = 288 px for the lanes and their one gap: the lanes
  // whole and a gap of 28 px.
  assert.deepEqual(unitLayout({ height: 630, chrome: 300, rowCount: 0 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 150, resonance: 110, gap: 28, compact: false },
  });
  // 600 - 300 - 62 (the canvas at a 20 px gap) = 238 px: the lanes shrink, 238 / 260 of 150 and
  // 110, 137.3 and 100.7, rounded down.
  assert.deepEqual(unitLayout({ height: 600, chrome: 300, rowCount: 0 }).lanes, {
    pitch: 137,
    resonance: 100,
    gap: 20,
    compact: false,
  });
});

test('a tall window keeps seven rows and grows the lanes, at most by 1.4', () => {
  // Room for the lanes: 1300 - 250 - 448 (seven rows and half the eighth) - 142 (canvas at 36 px gaps) = 460.
  assert.deepEqual(unitLayout({ height: 1300, chrome: 250, rowCount: 46 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 210, resonance: 154, gap: 36, compact: false },
  });
  // 1100 leaves exactly the full 260 px.
  assert.deepEqual(unitLayout({ height: 1100, chrome: 250, rowCount: 46 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 150, resonance: 110, gap: 36, compact: false },
  });
});

// Without gaps the canvas's fixed parts are 70 px: the gaps take up to 72 px, the lanes 260.
test('a window just short of full height narrows the gaps before it shrinks the lanes', () => {
  // 1080 - 234 - 448 - 70 = 328 for the lanes and their gaps: 68 px of gaps, 34 each.
  assert.deepEqual(unitLayout({ height: 1080, chrome: 234, rowCount: 46 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 150, resonance: 110, gap: 34, compact: false },
  });
  // 1052 leaves 300: the gaps at 20 and the lanes whole.
  assert.deepEqual(unitLayout({ height: 1052, chrome: 234, rowCount: 46 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 150, resonance: 110, gap: 20, compact: false },
  });
  // One pixel less and the lanes give it up: 259 / 260 of 150 and 110, 149.4 and 109.6, rounded down.
  assert.deepEqual(unitLayout({ height: 1051, chrome: 234, rowCount: 46 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 149, resonance: 109, gap: 20, compact: false },
  });
});

// With 20 px gaps the canvas's fixed parts are 110 px. The windows: seven rows and the half row 448,
// seven 420, six and the half 388, six 360, five and the half 328, five 300, four and the half 268,
// four 240.
test('a short window shrinks the lanes to their floors, then drops rows down to four, then the half row', () => {
  // 800 - 190 - 110 = 500: five rows and the half leave 172, the floors (100 + 72).
  assert.deepEqual(unitLayout({ height: 800, chrome: 190, rowCount: 46 }), {
    rows: 5,
    cut: true,
    lanes: { pitch: 100, resonance: 72, gap: 20, compact: false },
  });
  // 950 - 234 - 110 = 606: seven and the half leave 158, under the floors; six and the half leave
  // 218, 218 / 260 of 150 and 110, 125.8 and 92.2, rounded down.
  assert.deepEqual(unitLayout({ height: 950, chrome: 234, rowCount: 46 }), {
    rows: 6,
    cut: true,
    lanes: { pitch: 125, resonance: 92, gap: 20, compact: false },
  });
  // 800 - 260 - 110 = 430: four and the half leave 162, under the floors, so at four rows the half
  // row goes: four alone leave 190.
  assert.deepEqual(unitLayout({ height: 800, chrome: 260, rowCount: 46 }), {
    rows: 4,
    cut: false,
    lanes: { pitch: 109, resonance: 80, gap: 20, compact: false },
  });
  assert.deepEqual(
    unitLayout({ height: 500, chrome: 190, rowCount: 46 }),
    { rows: 4, cut: false, lanes: { pitch: 100, resonance: 72, gap: 20, compact: false } },
    'nothing fits: four rows on the floors'
  );
});

test('a short transcript gives its spare height to the lanes', () => {
  // Three rows take 176 px: 800 - 190 - 176 - 142 = 292 px of lanes, 1.123 times the full height,
  // 168.5 and 123.5 px rounded down.
  assert.deepEqual(unitLayout({ height: 800, chrome: 190, rowCount: 3 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 168, resonance: 123, gap: 36, compact: false },
  });
  // The same rows measured at 200 px, one phrase on two lines: 800 - 190 - 200 - 142 = 268 px,
  // 1.031 times, 154.6 and 113.4 px.
  assert.deepEqual(unitLayout({ height: 800, chrome: 190, rowCount: 3, rowsHeight: 200 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 154, resonance: 113, gap: 36, compact: false },
  });
});

// A "No words" row is 32 px (#1287 item 3); the window keeps its 448 px, so shorter rows let more show.
test('with "No words" rows the window keeps the height of seven rows and half the eighth', () => {
  // Three "No words" rows then 57 rows with words: 3 x 32 + 57 x 56 + 59 x 4 = 3524 px of rows.
  const rowsHeight = 3 * 32 + 57 * 56 + 59 * 4;
  // The three take 3 x 36 = 108 px with their gaps, five rows with words 5 x 60 = 300 more, and
  // the sixth runs 408 to 464 px, cut at 448 after 40 of its 56 px.
  assert.equal(windowHeight(7, 60, true, rowsHeight), 448);
  // The fit is the one 46 rows of 56 px get (the tall-window case above).
  assert.deepEqual(unitLayout({ height: 1100, chrome: 250, rowCount: 60, rowsHeight }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 150, resonance: 110, gap: 36, compact: false },
  });
  // A transcript of three "No words" rows and two rows with words, 3 x 32 + 2 x 56 + 4 x 4 = 224 px,
  // shows whole: 800 - 190 - 224 - 70 = 316 px for the lanes and their gaps, 56 px of gaps, 28 each.
  assert.equal(windowHeight(7, 5, true, 224), 224);
  assert.deepEqual(unitLayout({ height: 800, chrome: 190, rowCount: 5, rowsHeight: 224 }), {
    rows: 7,
    cut: true,
    lanes: { pitch: 150, resonance: 110, gap: 28, compact: false },
  });
});
