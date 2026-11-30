import assert from 'node:assert/strict';
import test from 'node:test';
import {
  bandDelta,
  followTop,
  pillPlace,
  spokenWord,
} from '../../web/app/studio/transcript-follow-logic';

test('the followed line sits a third of the way down the window', () => {
  // A 420 px window over 2000 px of rows: a line 900 px down scrolls to 900 - 140.
  assert.equal(followTop(900, 420, 1580), 760);
});

test('near the first rows the window stays at its top, near the last at its end', () => {
  assert.equal(followTop(60, 420, 1580), 0);
  assert.equal(followTop(1950, 420, 1580), 1580);
});

test('on a phone the page scrolls the line to a third of the band between the header and the docked timeline', () => {
  // Band 56 to 500 px: a third of its 444 px is 148, so the line's place is 204 px.
  assert.equal(bandDelta(700, { top: 56, bottom: 500 }), 496);
  assert.equal(bandDelta(100, { top: 56, bottom: 500 }), -104);
});

test('Follow playback points up from the top edge when the playing row is above the view', () => {
  assert.deepEqual(pillPlace({ top: 40, bottom: 96 }, { top: 100, bottom: 520 }), {
    edge: 'top',
    arrow: 'up',
  });
});

test('Follow playback points down from the bottom edge when the playing row is below the view', () => {
  assert.deepEqual(pillPlace({ top: 520, bottom: 576 }, { top: 100, bottom: 520 }), {
    edge: 'bottom',
    arrow: 'down',
  });
});

test('Follow playback has no arrow while the playing row is in view', () => {
  assert.deepEqual(pillPlace({ top: 300, bottom: 356 }, { top: 100, bottom: 520 }), {
    edge: 'bottom',
    arrow: null,
  });
  // A row cut by the edge is in view.
  assert.deepEqual(pillPlace({ top: 80, bottom: 136 }, { top: 100, bottom: 520 }), {
    edge: 'bottom',
    arrow: null,
  });
});

test('the spoken word keeps its mark through the gap until the next word starts', () => {
  const words = [{ start: 1.0 }, { start: 1.5 }, { start: 2.2 }];
  assert.equal(spokenWord(words, 0.9), -1);
  assert.equal(spokenWord(words, 1.0), 0);
  assert.equal(spokenWord(words, 1.45), 0);
  assert.equal(spokenWord(words, 1.5), 1);
  assert.equal(spokenWord(words, 2.19), 1);
  assert.equal(spokenWord(words, 9), 2);
  assert.equal(spokenWord([], 1), -1);
});
