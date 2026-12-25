// Which side of a band's edge a number belongs to, as the live gauge and the band scale read it
// (docs/design/near-margin.md): the edges are inside; the tolerance makes "at the edge", which keeps
// the pill of the side the value is on; the near reach is never less than twice the tolerance.
import assert from 'node:assert/strict';
import test from 'node:test';
import { bandReading } from '../../web/app/band-status';

const resonance = { low: 1175, high: 1300 };
const pitch = { low: 150, high: 200 };

test('a value exactly on either edge of the band is inside it', () => {
  // Resonance has a 0.5 ST margin and no published tolerance.
  for (const value of [1175, 1300]) {
    const reading = bandReading('resonance', value, resonance, 'Hz', { marginSt: 0.5 });
    assert.equal(reading.state, 'in', String(value));
    assert.equal(reading.side, null, String(value));
    assert.equal(reading.text, 'inside your band', String(value));
  }
});

test('the first value past an edge is near the band, on its own side', () => {
  const read = (value: number) =>
    bandReading('resonance', value, resonance, 'Hz', { marginSt: 0.5 });
  const over = read(1301);
  assert.deepEqual([over.state, over.text], ['near', 'near your band, 1 Hz over']);
  const under = read(1174);
  assert.deepEqual([under.state, under.text], ['near', 'near your band, 1 Hz under']);
});

test('at the edge, the pill says inside from inside the band and near from outside it', () => {
  // Within 2 Hz of an edge reads "at the edge": 151 and 199 are in the band, 149 and 201 are not.
  const read = (value: number) => {
    const { state, side, text } = bandReading('pitch', value, pitch, 'Hz', {
      marginSt: 1,
      tolerance: 2,
    });
    assert.equal(text, 'at the edge of your band', String(value));
    return [state, side];
  };
  assert.deepEqual(read(151), ['in', null]);
  assert.deepEqual(read(199), ['in', null]);
  assert.deepEqual(read(149), ['near', 'under']);
  assert.deepEqual(read(201), ['near', 'over']);
});

test("an exercise's wide tolerance moves the drawn near boundary as far as the status it draws", () => {
  // One semitone reaches 150 - 150 / 1.059463 = 8.4 Hz down and 200 * 1.059463 - 200 = 11.9 Hz up;
  // twice a 12 Hz tolerance is 24 Hz, so the near zone runs from 126 to 224 Hz.
  const read = (value: number) =>
    bandReading('pitch', value, pitch, 'Hz', { marginSt: 1, tolerance: 12 });
  assert.deepEqual(read(175).near, { low: 126, high: 224 });
  assert.deepEqual([read(126).state, read(125).state], ['near', 'out']);
  assert.deepEqual([read(224).state, read(225).state], ['near', 'out']);
});
