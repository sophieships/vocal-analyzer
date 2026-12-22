import assert from 'node:assert/strict';
import test from 'node:test';
import { bandStatus, bandStatusText, bandWidthSt } from '../../web/app/band-status';

// Expected boundaries are worked by hand: a Hz band's near zone runs from
// low / 2^(m/12) to high * 2^(m/12); 2^(1/12) = 1.059463, 2^(1/24) = 1.029302.

function state(
  metric: string,
  value: number,
  low: number,
  high: number,
  margin?: number,
  tolerance?: number
) {
  var status = bandStatus(metric, value, { low: low, high: high }, margin, tolerance);
  return status && status.state;
}

test('feminine pitch 165-255 with a 1 ST margin is near from 155.74 to 270.16 Hz', () => {
  // 165 / 1.059463 = 155.739; 255 * 1.059463 = 270.163.
  assert.equal(state('pitch', 155.8, 165, 255, 1), 'near');
  assert.equal(state('pitch', 155.7, 165, 255, 1), 'out');
  assert.equal(state('pitch', 270.1, 165, 255, 1), 'near');
  assert.equal(state('pitch', 270.2, 165, 255, 1), 'out');
  assert.equal(state('pitch', 200, 165, 255, 1), 'in');
  assert.equal(state('pitch', 165, 165, 255, 1), 'in');
});

test('a 145-175 pitch band reads 137 and 185 Hz near, 136 and 186 Hz outside', () => {
  assert.equal(state('pitch', 136.861775 - 1e-6, 145, 175, 1), 'out');
  assert.equal(state('pitch', 136.861775 + 1e-6, 145, 175, 1), 'near');
  assert.equal(state('pitch', 185.406042 - 1e-6, 145, 175, 1), 'near');
  assert.equal(state('pitch', 185.406042 + 1e-6, 145, 175, 1), 'out');
  assert.equal(state('pitch', 145.5, 145, 175, 1), 'in');
  assert.equal(state('pitch', 137, 145, 175, 1), 'near');
  assert.equal(state('pitch', 136, 145, 175, 1), 'out');
  assert.equal(state('pitch', 185, 145, 175, 1), 'near');
  assert.equal(state('pitch', 186, 145, 175, 1), 'out');
});

test('a narrow 150-160 pitch band keeps its own near zone on each side', () => {
  // 150 / 1.059463 = 141.58; 160 * 1.059463 = 169.51.
  assert.equal(state('pitch', 142, 150, 160, 1), 'near');
  assert.equal(state('pitch', 141, 150, 160, 1), 'out');
  assert.equal(state('pitch', 169, 150, 160, 1), 'near');
  assert.equal(state('pitch', 170, 150, 160, 1), 'out');
});

test('the near reach is never less than twice the tolerance', () => {
  // 60 / 1.059463 = 56.63, a 3.37 Hz reach; twice the 2 Hz tolerance is 4 Hz.
  assert.equal(state('pitch', 56, 60, 80, 1, 2), 'near');
  assert.equal(state('pitch', 55.9, 60, 80, 1, 2), 'out');
});

test('resonance 1175-1300 Hz with a 0.5 ST margin is near from 1141.6 to 1338.1 Hz', () => {
  // 1175 / 1.029302 = 1141.55; 1300 * 1.029302 = 1338.09.
  assert.equal(state('resonance', 1142, 1175, 1300, 0.5), 'near');
  assert.equal(state('resonance', 1141, 1175, 1300, 0.5), 'out');
  assert.equal(state('resonance', 1338, 1175, 1300, 0.5), 'near');
  assert.equal(state('resonance', 1339, 1175, 1300, 0.5), 'out');
});

test('expressiveness 3-6 ST adds its 0.5 ST margin to the edges', () => {
  assert.equal(state('expressiveness', 2.5, 3, 6, 0.5, 0.2), 'near');
  assert.equal(state('expressiveness', 2.4, 3, 6, 0.5, 0.2), 'out');
  assert.equal(state('expressiveness', 6.5, 3, 6, 0.5, 0.2), 'near');
  assert.equal(state('expressiveness', 6.6, 3, 6, 0.5, 0.2), 'out');
  assert.equal(state('expressiveness', 4.5, 3, 6, 0.5, 0.2), 'in');
});

test('resonance 1100-1175 Hz has near boundaries at 1068.685135 and 1209.430128 Hz', () => {
  assert.equal(state('resonance', 1068.685135 - 1e-6, 1100, 1175, 0.5), 'out');
  assert.equal(state('resonance', 1068.685135 + 1e-6, 1100, 1175, 0.5), 'near');
  assert.equal(state('resonance', 1209.430128 - 1e-6, 1100, 1175, 0.5), 'near');
  assert.equal(state('resonance', 1209.430128 + 1e-6, 1100, 1175, 0.5), 'out');
});

test('within the tolerance of an edge, on either side, reads at the edge', () => {
  assert.deepEqual(bandStatus('expressiveness', 3.1, { low: 3, high: 6 }, 0.5, 0.2), {
    state: 'edge',
    side: null,
    distance: 0,
  });
  var under = bandStatus('expressiveness', 2.8, { low: 3, high: 6 }, 0.5, 0.2);
  assert.equal(under && under.state, 'edge');
  assert.equal(under && under.side, 'under');
  var over = bandStatus('pitch', 257, { low: 165, high: 255 }, 1, 2);
  assert.deepEqual(over, { state: 'edge', side: 'over', distance: 2 });
  assert.equal(state('pitch', 258, 165, 255, 1, 2), 'near');
});

test('without a margin a value outside the band is outside', () => {
  assert.equal(state('pitch', 164, 165, 255), 'out');
  assert.equal(state('pitch', 164, 165, 255, 0), 'out');
});

test('a missing value or band gives no status', () => {
  assert.equal(bandStatus('pitch', null, { low: 165, high: 255 }, 1), null);
  assert.equal(bandStatus('pitch', undefined, { low: 165, high: 255 }, 1), null);
  assert.equal(bandStatus('pitch', NaN, { low: 165, high: 255 }, 1), null);
  assert.equal(bandStatus('pitch', 200, null, 1), null);
  assert.equal(bandStatus('pitch', 200, { low: null, high: 255 }, 1), null);
});

test('status wording names the state, the distance and the side', () => {
  var band = { low: 165, high: 255 };
  assert.equal(bandStatusText(bandStatus('pitch', 200, band, 1)!, 'Hz'), 'inside your band');
  assert.equal(
    bandStatusText(bandStatus('pitch', 254, band, 1, 2)!, 'Hz'),
    'at the edge of your band'
  );
  assert.equal(
    bandStatusText(bandStatus('pitch', 155.8, band, 1)!, 'Hz'),
    'near your band, 9 Hz under'
  );
  assert.equal(bandStatusText(bandStatus('pitch', 119, band, 1)!, 'Hz'), '46 Hz under your band');
  assert.equal(bandStatusText(bandStatus('pitch', 290, band, 1)!, 'Hz'), '35 Hz over your band');
  assert.equal(
    bandStatusText(bandStatus('pitch', 164.6, band, 1)!, 'Hz'),
    'near your band, just under'
  );
  assert.equal(bandStatusText(bandStatus('pitch', 164.8, band)!, 'Hz'), 'just under your band');
  assert.equal(
    bandStatusText(bandStatus('expressiveness', 2.4, { low: 3, high: 6 }, 0.5)!, 'ST'),
    '0.6 ST under your band'
  );
});

test('low confidence puts "about" before the number and keeps the state', () => {
  var band = { low: 165, high: 255 };
  assert.equal(
    bandStatusText(bandStatus('pitch', 119, band, 1)!, 'Hz', true),
    'about 46 Hz under your band'
  );
  assert.equal(
    bandStatusText(bandStatus('pitch', 160, band, 1)!, 'Hz', true),
    'near your band, about 5 Hz under'
  );
  assert.equal(bandStatusText(bandStatus('pitch', 200, band, 1)!, 'Hz', true), 'inside your band');
});

test('the distance rounds Hz to whole numbers and semitones to a tenth', () => {
  // 165 - 119.4 = 45.6 Hz; 3 - 2.66 = 0.34 ST, inside the 0.5 ST margin.
  assert.equal(
    bandStatusText(bandStatus('pitch', 119.4, { low: 165, high: 255 }, 1)!, 'Hz'),
    '46 Hz under your band'
  );
  assert.equal(
    bandStatusText(bandStatus('expressiveness', 2.66, { low: 3, high: 6 }, 0.5)!, 'ST'),
    'near your band, 0.3 ST under'
  );
});

test('band width is in semitones for Hz bands and in ST for expressiveness', () => {
  // 12 * log2(165 / 155) = 12 * 0.090197 = 1.0824.
  var width = bandWidthSt('pitch', { low: 155, high: 165 });
  assert.ok(width != null && Math.abs(width - 1.0824) < 1e-4, String(width));
  assert.equal(bandWidthSt('pitch', { low: 220, high: 440 }), 12);
  assert.equal(bandWidthSt('expressiveness', { low: 3, high: 6 }), 3);
  assert.equal(bandWidthSt('pitch', { low: 165, high: 155 }), null);
  assert.equal(bandWidthSt('pitch', { low: 0, high: 155 }), null);
});
