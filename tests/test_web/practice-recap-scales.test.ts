// The Practice recap's pitch and resonance lines (web/app/practice/recap-scales.ts): Standing
// band-scales placed by canonical Hz. Expected numbers are worked by hand.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { recapScales } from '../../web/app/practice/recap-scales';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
Object.assign(globalThis, { document: new JSDOM('<body></body>').window.document });

const read = (node: HTMLElement) => ({
  value: node.querySelector('.bs-value')!.textContent,
  cue: node.querySelector('.bs-overflow')?.textContent ?? null,
  pill: node.querySelector('.va-status-pill')?.textContent ?? null,
  status: node.querySelector('.va-status-pill')?.getAttribute('data-status') ?? null,
  dot: node.querySelector<HTMLElement>('.bs-dot')?.style.left ?? null,
  overflow: node.querySelector('.bs-dot')?.getAttribute('data-overflow') ?? null,
});

test('the recap places resonance by canonical Hz and only then shows VTL cm', () => {
  const margins = { pitch: 1, resonance: 0.5 };
  const input = {
    medianPitch: 182.5,
    medianDispersion: 1100,
    pitchBand: null,
    pitchRange: 'your band' as const,
    resonanceBand: { low: 1000, high: 1200 },
    margins,
  };
  // 1000-1200 is 200 wide: 800-1400 (near 1000 / 1.029302 = 971.5 to 1235.2 lies inside); 1100 Hz is at 50 %.
  const [pitch, hz] = recapScales({ ...input, resonanceUnit: 'dispersion_hz' });
  assert.deepEqual(read(hz), {
    value: '1100 Hz',
    cue: null,
    pill: 'inside the target',
    status: 'in',
    dot: '50%',
    overflow: null,
  });
  assert.deepEqual(read(pitch), {
    value: '183 Hz',
    cue: null,
    pill: 'no band',
    status: 'none',
    dot: '51.25%',
    overflow: null,
  });
  // VTL = 35000 / (2 * Hz) = 17500 / Hz: 15.9 cm at 1100 Hz; the low edge 1000 Hz reads 17.5 cm and the high edge 1200 Hz 14.6 cm.
  const cm = recapScales({ ...input, resonanceUnit: 'vtl_cm' })[1];
  assert.deepEqual(read(cm), {
    value: '15.9 cm',
    cue: null,
    pill: 'inside the target',
    status: 'in',
    dot: '50%',
    overflow: null,
  });
  assert.deepEqual(
    [...cm.querySelectorAll('.bs-edge')].map((edge) => edge.textContent),
    ['17.5 cm', '14.6 cm']
  );
});

test('a recap pitch under its scale reads one status, without "below the scale"', () => {
  const margins = { pitch: 1, resonance: 0.5 };
  // 170-190 is 20 wide: 150-210 (near 160.5-201.3 lies inside). 120 Hz clamps to 0 % and is 170 - 120 = 50 Hz under.
  const [pitch] = recapScales({
    medianPitch: 120,
    medianDispersion: null,
    pitchBand: { low: 170, high: 190 },
    pitchRange: 'the target',
    resonanceBand: null,
    margins,
    resonanceUnit: 'dispersion_hz',
  });
  assert.deepEqual(read(pitch), {
    value: '120 Hz',
    cue: null,
    pill: '50 Hz under the target',
    status: 'out',
    dot: '0%',
    overflow: 'under',
  });
});
