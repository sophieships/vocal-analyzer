import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import test from 'node:test';
import { channelRead } from '../../web/app/metric-channels';
import { headline, type MetricRead } from '../../web/app/metric-words';

const PITCH = { low: 165, high: 255 };
const RESONANCE = { low: 1175, high: 1300 };
const EXPRESSIVENESS = { low: 3, high: 6 };

function read(
  metric: MetricRead['metric'],
  value: number | null,
  prior: number | null,
  band: MetricRead['band'],
  status: MetricRead['status'],
  unit = metric === 'expressiveness' ? 'ST' : 'Hz'
): MetricRead {
  return { metric, value, prior, band, status, unit };
}
const inside = { state: 'in', side: null, distance: 0 } as const;
const under = (distance: number) => ({ state: 'out', side: 'under', distance }) as const;
const near = (distance: number, side: 'under' | 'over') =>
  ({ state: 'near', side, distance }) as const;

test('Compare shows the earlier pitch and resonance with their date at every duration', async (t) => {
  const { JSDOM } = createRequire(new URL('../web_golden/package.json', import.meta.url))('jsdom');
  const { window } = new JSDOM('<body></body>', { url: 'http://localhost/' });
  window.HTMLCanvasElement.prototype.getContext = () => null;
  window.HTMLMediaElement.prototype.pause = () => {};
  Object.assign(globalThis, { window, document: window.document, Audio: window.Audio });
  t.after(() => window.close());
  const { compare } = await import('../../web/app/studio/compare');
  const audio_info = { sample_rate: 16000, setup_fingerprint: 'a'.repeat(32) };
  const a = {
    id: 'a',
    dateLabel: 'Oct 9',
    audio_info,
    headlines: { f0: 130, formant_dispersion: 980 },
  };
  const b = {
    id: 'b',
    dateLabel: 'Oct 18',
    audio_info,
    durationSeconds: 60,
    headlines: { f0: 170, formant_dispersion: 1230 },
  };
  for (const durationSeconds of [3.69, 3.71, 47.99, 48.01]) {
    const section = compare.render({ a: { ...a, durationSeconds }, b });
    const rows = [...section.querySelectorAll('.va-compare__row')];
    assert.deepEqual(
      rows.map((row) => [
        row.querySelector('.bs-value')?.textContent,
        row.querySelector(':scope > .va-caption')?.textContent,
      ]),
      [
        ['170 Hz', 'Oct 9, 130 Hz'],
        ['1230 Hz', 'Oct 9, 980 Hz'],
      ]
    );
    assert.doesNotMatch(section.textContent!, /higher than|lower than|steady since/);
    compare.clear();
  }
});

test('the headline names every banded metric and groups those with the same phrase', () => {
  assert.equal(
    headline([
      read('pitch', 219, null, PITCH, inside),
      read('resonance', 1129, null, RESONANCE, under(46)),
      read('expressiveness', 4.2, null, EXPRESSIVENESS, inside),
    ]),
    'Your pitch and expressiveness sat inside your bands; your resonance sat 46 Hz under your band.'
  );
  assert.equal(
    headline([
      read('pitch', 219, null, PITCH, inside),
      read('resonance', 1200, null, RESONANCE, inside),
      read('expressiveness', 4.2, null, EXPRESSIVENESS, inside),
    ]),
    'Your pitch, resonance and expressiveness all sat inside your bands.'
  );
  assert.equal(
    headline([
      read('pitch', 219, null, PITCH, inside),
      read('resonance', 1200, null, RESONANCE, inside),
      read('expressiveness', null, null, EXPRESSIVENESS, null),
    ]),
    'Your pitch and resonance both sat inside your bands.'
  );
  assert.equal(
    headline([read('resonance', 1320, null, RESONANCE, near(20, 'over'))]),
    'Your resonance sat near your band, 20 Hz over.'
  );
});

test('tracking only, the headline states pitch and resonance', () => {
  assert.equal(
    headline([
      read('pitch', 223, null, null, null),
      read('resonance', 1129, null, null, null),
      read('expressiveness', 4.2, null, null, null),
    ]),
    'Your pitch was 223 Hz and your resonance 1129 Hz.'
  );
  assert.equal(
    headline([read('resonance', 14.0, null, null, null, 'cm')]),
    'Your resonance was 14.0 cm.'
  );
  assert.equal(headline([read('pitch', null, null, null, null)]), null);
});

test('the headline hedges a low-confidence distance as the scale below it does', () => {
  const pitch = channelRead('f0', 119, null, { pitch: PITCH }, {}, 'dispersion_hz', {
    approx: true,
  });
  assert.equal(pitch.reading.text, 'about 46 Hz under your band');
  const resonance = channelRead(
    'formant_dispersion',
    1129,
    null,
    { resonance: RESONANCE },
    {},
    'dispersion_hz'
  );
  assert.equal(
    headline([pitch.read, resonance.read]),
    'Your pitch sat about 46 Hz under your band; your resonance sat 46 Hz under your band.'
  );
});

test('in centimeters, a reading that rounds to the band edge keeps the centimeter side', () => {
  const band = { low: 1100, high: 1300 };
  const at = (hz: number, unit: string, tolerance?: number) =>
    channelRead('formant_dispersion', hz, null, { resonance: band }, { resonance: 0.5 }, unit, {
      tolerance,
    });
  // 1099.6 Hz and the 1100 Hz edge are both 15.9 cm; a lower dispersion is a longer tract.
  const low = at(1099.6, 'vtl_cm');
  assert.equal(low.reading.text, 'near your band, just over');
  assert.equal(headline([low.read]), 'Your resonance sat near your band, just over.');
  assert.equal(at(1300.4, 'vtl_cm').reading.text, 'near your band, just under');
  // The scale draws on the Hz axis in either unit, so its side stays the Hz side.
  assert.equal(low.reading.side, 'under');
  assert.equal(at(1300.4, 'vtl_cm').reading.side, 'over');
  // A reading clearly outside the centimeter band, and every reading in Hz.
  assert.equal(at(1080, 'vtl_cm').reading.text, 'near your band, 0.3 cm over');
  assert.equal(at(1099.6, 'dispersion_hz').reading.text, 'near your band, just under');
  assert.equal(at(1098, 'dispersion_hz').reading.text, 'near your band, 2 Hz under');
  // At the edge, and inside the band, no side is stated.
  assert.equal(at(1099.6, 'vtl_cm', 3).reading.text, 'at the edge of your band');
  assert.equal(at(1100.4, 'vtl_cm', 3).read.status?.side, null);
  assert.equal(at(1100.4, 'vtl_cm').reading.text, 'inside your band');
});
