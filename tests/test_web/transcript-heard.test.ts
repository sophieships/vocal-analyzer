import assert from 'node:assert/strict';
import test from 'node:test';
import { heardAbove } from '../../web/app/studio/transcript-heard';

// The transcript's window from 100 to 400 px; a popover 60 px tall, 4 px from the word.
const area = { top: 100, bottom: 400 };

test('the popover goes under the word while it fits there', () => {
  assert.equal(heardAbove({ top: 300, bottom: 320 }, 60, area), false);
  assert.equal(
    heardAbove({ top: 316, bottom: 336 }, 60, area),
    false,
    'its foot at 400 px exactly'
  );
});

test("in the window's last row the popover goes above the word", () => {
  assert.equal(heardAbove({ top: 360, bottom: 380 }, 60, area), true);
});

test('where it fits neither way, it stays under the word', () => {
  assert.equal(heardAbove({ top: 130, bottom: 380 }, 60, area), false);
});
