import assert from 'node:assert/strict';
import test from 'node:test';
import { loopRange, phraseLoop } from '../../web/app/studio/phrase-loop';
import type { TranscriptRow } from '../../web/app/studio/transcript-rows-logic';

const row = (start: number, end: number) =>
  ({ kind: 'phrase', start, end, words: [], inBand: null }) as unknown as TranscriptRow;
// Rows 2–5 s, 8–12 s and 20–24 s of a 30 s take.
const ROWS = [row(2, 5), row(8, 12), row(20, 24)];

function setup(time = 0) {
  const audio = {
    currentTime: time,
    duration: 30,
    seeks: [] as number[],
    seek(t: number) {
      this.seeks.push(t);
      this.currentTime = t;
    },
  };
  const changes: boolean[] = [];
  const loop = phraseLoop(audio, (on) => changes.push(on));
  loop.setRows(ROWS);
  return { audio, changes, loop };
}

test('a loop runs from a tenth of a second before the row to three tenths after it, inside the take', () => {
  assert.deepEqual(loopRange(row(8, 12), 30), { start: 7.9, end: 12.3 });
  assert.deepEqual(loopRange(row(0.05, 29.9), 30), { start: 0, end: 30 });
});

test('turned on inside a row, the loop takes that row and leaves the playhead where it is', () => {
  const { audio, changes, loop } = setup(9.5);
  loop.toggle();
  assert.deepEqual(loop.range, { start: 7.9, end: 12.3 });
  assert.deepEqual(audio.seeks, []);
  assert.deepEqual(changes, [true]);
});

test('turned on in a gap, the loop takes the next row and the playhead moves to its start', () => {
  const { audio, loop } = setup(15);
  loop.toggle();
  assert.deepEqual(loop.range, { start: 19.9, end: 24.3 });
  assert.deepEqual(audio.seeks, [19.9]);
});

test('past the loop end the playhead returns to its start; before it nothing moves', () => {
  const { audio, loop } = setup(9.5);
  loop.toggle();
  assert.equal(loop.tick(12.2), false);
  assert.equal(loop.tick(12.31), true);
  assert.deepEqual(audio.seeks, [7.9]);
});

test('a seek moves the loop to the row there', () => {
  const { loop } = setup(9.5);
  loop.toggle();
  loop.seeking(3);
  assert.deepEqual(loop.range, { start: 1.9, end: 5.3 });
});

test('at the end of the recording a loop on returns to its start; off, the recording ends', () => {
  const on = setup(21);
  on.loop.toggle();
  assert.equal(on.loop.ended(), true);
  assert.deepEqual(on.audio.seeks, [19.9]);
  const off = setup(21);
  assert.equal(off.loop.ended(), false);
  assert.deepEqual(off.audio.seeks, []);
});

test('turned off, the loop no longer moves the playhead', () => {
  const { audio, changes, loop } = setup(9.5);
  loop.toggle();
  loop.toggle();
  assert.equal(loop.range, null);
  assert.equal(loop.tick(13), false);
  assert.deepEqual(audio.seeks, []);
  assert.deepEqual(changes, [true, false]);
});

test('new rows move a loop on to the row under the playhead, and no rows turn it off', () => {
  const { changes, loop } = setup(9.5);
  loop.toggle();
  loop.setRows([row(9, 10), row(10.5, 12)]);
  assert.deepEqual(loop.range, { start: 8.9, end: 10.3 });
  loop.setRows([]);
  assert.equal(loop.range, null);
  assert.deepEqual(changes, [true, false]);
});

test('without rows the loop stays off', () => {
  const { changes, loop } = setup(9.5);
  loop.setRows([]);
  loop.toggle();
  assert.equal(loop.range, null);
  assert.deepEqual(changes, []);
});
