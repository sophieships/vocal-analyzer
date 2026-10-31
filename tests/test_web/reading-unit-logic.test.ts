import assert from 'node:assert/strict';
import test from 'node:test';
import { canvasHeight, unitLayout, windowHeight } from '../../web/app/studio/reading-unit-logic';

// Rows are 56 px with 4 px between them; a window with more rows to follow shows half of the next.
test('the rows window holds its rows and half of the next when more follow', () => {
  assert.equal(windowHeight(7, 46), 7 * 56 + 6 * 4 + 4 + 28);
  assert.equal(windowHeight(7, 7), 7 * 56 + 6 * 4, 'no cut row when every row shows');
  assert.equal(windowHeight(4, 3), 3 * 56 + 2 * 4, 'a short transcript shows all its rows');
  assert.equal(windowHeight(5, 0), 0);
});

// The canvas: the first lane's name (20, none when compact), the lanes and the gaps after each,
// the words lane (28) and the axis (22).
test('the canvas stacks the label, the lanes with their gaps, the words lane and the axis', () => {
  assert.equal(canvasHeight({ pitch: 100, resonance: 80, gap: 10, compact: false }), 270);
  assert.equal(canvasHeight({ pitch: 100, resonance: 80, gap: 10, compact: true }), 250);
});

test('a tall window keeps seven rows and grows the lanes, at most by 1.4', () => {
  // Room for the lanes: 1300 - 250 - 448 (seven rows and a cut eighth) - 142 (canvas at 36 px gaps) = 460.
  assert.deepEqual(unitLayout({ height: 1300, chrome: 250, rowCount: 46 }),
    { rows: 7, lanes: { pitch: 210, resonance: 154, gap: 36, compact: false } });
  // 1100 leaves exactly the full 260 px.
  assert.deepEqual(unitLayout({ height: 1100, chrome: 250, rowCount: 46 }),
    { rows: 7, lanes: { pitch: 150, resonance: 110, gap: 36, compact: false } });
});

test('a short window shrinks the lanes to their floors before it drops rows, and keeps four', () => {
  // With 20 px gaps the canvas's fixed parts are 110 px. Seven rows leave 52 px for the lanes,
  // six 112, five 172: the floors, 100 + 72.
  assert.deepEqual(unitLayout({ height: 800, chrome: 190, rowCount: 46 }),
    { rows: 5, lanes: { pitch: 100, resonance: 73, gap: 20, compact: false } });
  // Seven rows leave 158 px: under the floors, so a row goes and the lanes take 218 px.
  assert.deepEqual(unitLayout({ height: 950, chrome: 234, rowCount: 46 }),
    { rows: 6, lanes: { pitch: 126, resonance: 92, gap: 20, compact: false } });
  assert.deepEqual(unitLayout({ height: 500, chrome: 190, rowCount: 46 }),
    { rows: 4, lanes: { pitch: 100, resonance: 72, gap: 20, compact: false } }, 'nothing fits: four rows on the floors');
});

test('a short transcript gives its spare height to the lanes', () => {
  // Three rows take 176 px: 800 - 190 - 176 - 142 = 292 px of lanes, 1.123 times the full height.
  assert.deepEqual(unitLayout({ height: 800, chrome: 190, rowCount: 3 }),
    { rows: 7, lanes: { pitch: 168, resonance: 124, gap: 36, compact: false } });
});
