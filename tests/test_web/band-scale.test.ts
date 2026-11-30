// The band-scale's domain rule (D10), its drawing at each size and the status pill
// (web/app/components/band-domain.ts, band-scale.ts, status-pill.ts), fed by bandReading in
// web/app/band-status.ts. Expected numbers are worked by hand; 2^(1/12) = 1.0594630944, 2^(1/24) = 1.0293022366.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { domainFor, place } from '../../web/app/components/band-domain';
import { bandScale, type BandScaleProps } from '../../web/app/components/band-scale';
import { bandReading } from '../../web/app/band-status';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
Object.assign(globalThis, { document: new JSDOM('<body></body>').window.document });

const FALLBACK = { min: 80, max: 280 };
// The domain of a pitch band under the served 1 semitone near margin.
const pitchDomain = (low: number, high: number, contour?: { low: number; high: number }) =>
  domainFor(
    { low, high },
    {
      near: bandReading('pitch', null, { low, high }, 'Hz', { marginSt: 1 }).near,
      contour,
      fallback: FALLBACK,
    }
  );
const fixed = (domain: { min: number; max: number }) => [
  domain.min.toFixed(6),
  domain.max.toFixed(6),
];
const scale = (more: Partial<BandScaleProps>) => {
  const props = {
    metric: 'pitch',
    size: 'standing',
    label: 'Median pitch',
    value: 200,
    band: { low: 165, high: 255 },
    unit: 'Hz',
    fallback: FALLBACK,
    ...more,
  } as const;
  return bandScale({
    ...props,
    reading: bandReading('pitch', props.value, props.band, 'Hz', { marginSt: 1 }),
  });
};
const read = (node: HTMLElement) => ({
  value: node.querySelector('.bs-value')!.textContent,
  cue: node.querySelector('.bs-overflow')?.textContent ?? null,
  pill: node.querySelector('.va-status-pill')?.textContent ?? null,
  status: node.querySelector('.va-status-pill')?.getAttribute('data-status') ?? null,
  dot: node.querySelector<HTMLElement>('.bs-dot')?.style.left ?? null,
  overflow: node.querySelector('.bs-dot')?.getAttribute('data-overflow') ?? null,
});

test('a steady goal spans the band plus one band width on each side', () => {
  // 165-255 is 90 wide: 75-345. Its near boundary, 165 / 1.059463 = 155.74 to 255 * 1.059463 = 270.16, lies inside.
  assert.deepEqual(pitchDomain(165, 255), { min: 75, max: 345 });
  // 145-175 is 30 wide: 115-205. Near boundary 136.86-185.41 lies inside.
  assert.deepEqual(pitchDomain(145, 175), { min: 115, max: 205 });
});

test('a narrow goal widens to its effective near boundary', () => {
  // 145-146 plus one width is only 144-147. The served pitch margin is 1 semitone:
  // 145 / 2^(1/12) = 145 / 1.0594630944 = 136.861775 and 146 * 1.0594630944 = 154.681612.
  assert.deepEqual(fixed(pitchDomain(145, 146)), ['136.861775', '154.681612']);
});

test('a moving contour sets the domain on its own; no goal uses the fallback', () => {
  const contour = { low: 120, high: 240 };
  assert.deepEqual(pitchDomain(165, 255, contour), { min: 120, max: 240 });
  assert.deepEqual(domainFor(null, { fallback: FALLBACK }), { min: 80, max: 280 });
});

test('600 and 900 Hz both clamp to the top of 75-345 and keep their own numbers', () => {
  assert.deepEqual(place(600, { min: 75, max: 345 }), { fraction: 1, overflow: 'over' });
  assert.deepEqual(place(900, { min: 75, max: 345 }), { fraction: 1, overflow: 'over' });
  assert.deepEqual(place(30, { min: 75, max: 345 }), { fraction: 0, overflow: 'under' });
  // 600 - 255 = 345 and 900 - 255 = 645 Hz over the band. The status gives the distance, so no cue.
  assert.deepEqual(read(scale({ value: 600 })), {
    value: '600 Hz',
    cue: null,
    pill: '345 Hz over your band',
    status: 'out',
    dot: '100%',
    overflow: 'over',
  });
  assert.deepEqual(read(scale({ value: 900 })), {
    value: '900 Hz',
    cue: null,
    pill: '645 Hz over your band',
    status: 'out',
    dot: '100%',
    overflow: 'over',
  });
});

test('a value under the scale reads one status: the distance under the band, without "below the scale"', () => {
  // 30 Hz clamps to the bottom of 75-345; 165 - 30 = 135 Hz under the band.
  const node = scale({ size: 'hero', value: 30 });
  assert.deepEqual(read(node), {
    value: '30 Hz',
    cue: null,
    pill: '135 Hz under your band',
    status: 'out',
    dot: '0%',
    overflow: 'under',
  });
  assert.doesNotMatch(node.textContent!, /below the scale/);
});

test('without a band the pill gives no status, so a value beyond the fallback keeps its cue', () => {
  // The 80-280 fallback: 40 Hz clamps to the bottom edge and 300 Hz to the top.
  assert.deepEqual(read(scale({ band: null, value: 40 })), {
    value: '40 Hz',
    cue: 'below the scale',
    pill: 'no band',
    status: 'none',
    dot: '0%',
    overflow: 'under',
  });
  assert.deepEqual(read(scale({ band: null, value: 300 })), {
    value: '300 Hz',
    cue: 'above the scale',
    pill: 'no band',
    status: 'none',
    dot: '100%',
    overflow: 'over',
  });
});

test('inside, the lozenge fills and the dot sits on the 75-345 scale', () => {
  const node = scale({ value: 200 });
  // (200 - 75) / 270 = 46.30 %; the band starts at (165 - 75) / 270 = 33.33 % and is 90 / 270 wide.
  assert.deepEqual(read(node), {
    value: '200 Hz',
    cue: null,
    pill: 'inside your band',
    status: 'in',
    dot: '46.3%',
    overflow: null,
  });
  const band = node.querySelector<HTMLElement>('.bs-band')!;
  assert.deepEqual(
    [band.style.left, band.style.width, band.hasAttribute('data-inside')],
    ['33.33%', '33.33%', true]
  );
  assert.deepEqual(
    [...node.querySelectorAll('.bs-edge')].map((edge) => edge.textContent),
    ['165 Hz', '255 Hz']
  );
  assert.equal(node.querySelector('.bs-connector'), null);
});

test('outside, a connector runs to the nearest edge in the near or out color', () => {
  // 160 is 5 Hz under 165, inside the near reach down to 155.74.
  const near = scale({ value: 160 });
  assert.equal(read(near).pill, 'near your band, 5 Hz under');
  const connector = near.querySelector<HTMLElement>('.bs-connector')!;
  // From (160 - 75) / 270 = 31.48 % to 33.33 %: 1.85 % long.
  assert.deepEqual(
    [connector.style.left, connector.style.width, connector.getAttribute('data-status')],
    ['31.48%', '1.85%', 'near']
  );
  assert.equal(near.querySelector('.bs-band')!.hasAttribute('data-inside'), false);
  const out = scale({ value: 150 });
  assert.deepEqual(
    [read(out).pill, out.querySelector('.bs-connector')!.getAttribute('data-status')],
    ['15 Hz under your band', 'out']
  );
});

test('the tracking-only profile draws the rail and dot and says no band', () => {
  const node = scale({ band: null, value: 180 });
  // The 80-280 fallback: (180 - 80) / 200 = 50 %.
  assert.deepEqual(read(node), {
    value: '180 Hz',
    cue: null,
    pill: 'no band',
    status: 'none',
    dot: '50%',
    overflow: null,
  });
  assert.equal(node.querySelector('.bs-band'), null);
  assert.equal(node.querySelector('.bs-connector'), null);
});

test('the inline size draws no edge numbers, and expressiveness reads in semitones', () => {
  assert.equal(scale({ size: 'inline' }).querySelectorAll('.bs-edge').length, 0);
  const band = { low: 3, high: 6 };
  const expressive = bandScale({
    metric: 'expressiveness',
    size: 'hero',
    label: 'Expressiveness',
    value: 4.2,
    band,
    unit: 'ST',
    reading: bandReading('expressiveness', 4.2, band, 'ST', { marginSt: 0.5 }),
    fallback: { min: 0, max: 10 },
  });
  // 3-6 ST is 3 wide: 0-9 ST (the 0.5 ST margin reaches 2.5-6.5), so 4.2 sits at 4.2 / 9 = 46.67 %.
  assert.deepEqual(read(expressive), {
    value: '4.2 ST',
    cue: null,
    pill: 'inside your band',
    status: 'in',
    dot: '46.67%',
    overflow: null,
  });
});

test('a low-confidence value draws a hollow dot and the Lower confidence chip; an explain control sits beside the label', () => {
  const explain = document.createElement('button');
  explain.textContent = '?';
  const node = scale({ size: 'hero', value: 150, lowConfidence: true, explain });
  assert.equal(node.querySelector('.bs-dot')!.getAttribute('data-confidence'), 'low');
  assert.equal(node.querySelector('.va-chip')!.textContent, 'Lower confidence');
  assert.deepEqual(
    [...node.querySelector('.bs-title')!.children].map((child) => child.textContent),
    ['Median pitch', '?']
  );
  const plain = scale({ size: 'hero', value: 150 });
  assert.equal(plain.querySelector('.bs-dot')!.hasAttribute('data-confidence'), false);
  assert.equal(plain.querySelector('.va-chip'), null);
  assert.equal(plain.querySelector('.bs-title'), null);
  // Without a value there is no dot to mark and no chip.
  assert.equal(
    scale({ size: 'hero', value: null, lowConfidence: true }).querySelector('.va-chip'),
    null
  );
});
