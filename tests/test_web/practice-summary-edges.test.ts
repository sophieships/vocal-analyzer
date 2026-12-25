// The numbers shown during and right after a practice take, at the edges of their rules.
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  exerciseBand,
  median,
  onContourPercent,
  percentile,
  summarize,
  takeQuality,
} from '../../web/app/practice-logic';

// Voiced pitch readings in Hz, in the order they arrived. The first two cross 100 Hz, where
// sorting numbers as text would go wrong.
const TAKES = [[220, 95, 100, 130, 98], [101, 99, 240, 87, 160, 110], [180, 181, 179, 180], [205]];
const BAND = { low: 98, high: 180 };
const inBand = (pitch: number[], low = BAND.low, high = BAND.high) =>
  summarize(pitch, [], low, high).percentInTarget;

test('readings exactly on either edge of the band count as in the band', () => {
  // 165 and 255 are the edges; 164.9 and 255.1 are just outside: 2 of 4.
  assert.equal(inBand([165, 255, 164.9, 255.1], 165, 255), 50);
  assert.equal(inBand([165, 165], 165, 255), 100);
  assert.equal(inBand([255, 255], 165, 255), 100);
});

test('the first and the last reading of a take both count toward the share in band', () => {
  // 1 of 4 readings is inside, wherever it falls.
  assert.equal(inBand([200, 100, 100, 100], 165, 255), 25);
  assert.equal(inBand([100, 100, 100, 200], 165, 255), 25);
});

test('the median and the range order readings by size across 100 Hz', () => {
  // By size: 95, 98, 100, 130, 220. The middle one is 100.
  assert.equal(median([220, 95, 100, 130, 98]), 100);
  // By size: 87, 99, 101, 110, 160, 240. The middle two average (101 + 110) / 2 = 105.5.
  assert.equal(median([101, 99, 240, 87, 160, 110]), 105.5);
  // Five readings put the quarters on whole positions, 0.25 * 4 = 1 and 0.75 * 4 = 3: 98 and 130.
  assert.equal(percentile([220, 95, 100, 130, 98], 0.25), 98);
  assert.equal(percentile([220, 95, 100, 130, 98], 0.75), 130);
  // Six readings put the lower quarter at 0.25 * 5 = 1.25: 99 + 0.25 * (101 - 99) = 99.5.
  assert.equal(percentile([101, 99, 240, 87, 160, 110], 0.25), 99.5);
});

test('an exercise with one target still has a band around it', () => {
  assert.deepEqual(exerciseBand({ targets: [{ value: 180 }], tolerance: 10 }), {
    low: 170,
    high: 190,
  });
});

test('the share on the contour rounds to the nearest whole percent', () => {
  // 1 of 3 is 33.3 and 2 of 3 is 66.7.
  assert.equal(onContourPercent(1, 3), 33);
  assert.equal(onContourPercent(2, 3), 67);
});

test('a take is called clipped above 2 percent, and a short take can still be mostly silent', () => {
  const kind = (durationS: number, voicedS: number, clippingFraction: number) =>
    takeQuality({ durationS, voicedS, clippingFraction }).kind;
  assert.equal(kind(10, 9, 0.02), 'fine');
  assert.equal(kind(10, 9, 0.03), 'clipping');
  // 0.2 s of voice in 0.8 s is 25 percent, under the 40 a take needs.
  assert.equal(kind(0.8, 0.2, 0), 'little-voice');
  assert.equal(kind(0.8, 0.6, 0), 'fine');
});

test('raising every reading by the same number of Hz raises the median by exactly that', () => {
  for (const pitch of TAKES)
    for (const shift of [1, 7, 50]) {
      const raised = pitch.map((hz) => hz + shift);
      assert.equal(median(raised), median(pitch)! + shift, `${pitch} raised by ${shift}`);
      assert.equal(
        summarize(raised, [], null, null).medianPitch,
        summarize(pitch, [], null, null).medianPitch! + shift
      );
    }
});

test('playing the readings backwards leaves the median, the range and the share in band alone', () => {
  for (const pitch of TAKES) {
    const reversed = [...pitch].reverse();
    assert.equal(median(reversed), median(pitch), `median of ${pitch}`);
    for (const p of [0.05, 0.25, 0.75, 0.95])
      assert.equal(percentile(reversed, p), percentile(pitch, p), `${p} of ${pitch}`);
    assert.equal(inBand(reversed), inBand(pitch), `share of ${pitch}`);
  }
});

test('repeating a take leaves its shares alone', () => {
  for (const pitch of TAKES) assert.equal(inBand([...pitch, ...pitch]), inBand(pitch));
  for (const [within, scored] of [
    [1, 3],
    [2, 7],
    [5, 5],
    [0, 4],
  ])
    assert.equal(onContourPercent(2 * within, 2 * scored), onContourPercent(within, scored));
});
