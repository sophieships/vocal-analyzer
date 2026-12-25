// The live gauge and the personal reference on its value axis (web/app/components/live-gauge.ts,
// personal-reference.ts), read with bandReading (web/app/band-status.ts). Positions are `top`
// percentages, 0 % at the domain's maximum; expected numbers are worked by hand.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { liveGauge, type LiveFrame } from '../../web/app/components/live-gauge';
import { mark } from '../../web/app/practice/snapshot-reference';
import { bandReading } from '../../web/app/band-status';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
Object.assign(globalThis, { document: new JSDOM('<body></body>').window.document });

const PITCH_FALLBACK = { min: 80, max: 280 };
const hz = { numeral: (v: number) => String(Math.round(v)), unit: () => 'Hz' };

function pitchGauge(
  band: { low: number; high: number } | null,
  contour: { low: number; high: number } | null = null
) {
  const gauge = liveGauge({ metric: 'pitch', name: 'Pitch', ...hz });
  const near = band ? bandReading('pitch', null, band, 'Hz', { marginSt: 1 }).near : null;
  gauge.setScale({ band, near, contour, fallback: PITCH_FALLBACK });
  const frame = (value: number, more: Partial<LiveFrame> = {}): LiveFrame => ({
    value,
    marker: value,
    reading: bandReading('pitch', value, band, 'Hz', { marginSt: 1 }),
    trace: '',
    ...more,
  });
  // A reading held for the 150 ms the pill needs before it names a new state.
  let clockMs = 0;
  const show = (value: number, more: Partial<LiveFrame> = {}) => {
    gauge.render(frame(value, { atMs: clockMs, ...more }));
    gauge.render(frame(value, { atMs: clockMs + 150, ...more }));
    clockMs += 1000;
  };
  return { gauge, frame, show };
}

const q = (gauge: { root: HTMLElement }, selector: string) =>
  gauge.root.querySelector<HTMLElement>(selector)!;
const read = (gauge: { root: HTMLElement }) => ({
  value: q(gauge, '.lg-value').textContent,
  cue: q(gauge, '.lg-overflow').hidden ? null : q(gauge, '.lg-overflow').textContent,
  pill: q(gauge, '.va-status-pill').textContent,
  status: gauge.root.getAttribute('data-status'),
  marker: q(gauge, '.lg-marker').style.top,
  overflow: q(gauge, '.lg-marker').getAttribute('data-overflow'),
});

test('a steady goal holds the D10 domain: 165-255 Hz draws 75-345 with the zone at the band', () => {
  const { gauge, show } = pitchGauge({ low: 165, high: 255 });
  assert.deepEqual(gauge.domain(), { min: 75, max: 345 });
  // The zone runs from 255 Hz, (345 - 255) / 270 = 33.33 % from the top, down to 165 Hz at 66.67 %.
  const zone = q(gauge, '.lg-zone');
  assert.deepEqual([zone.hidden, zone.style.top, zone.style.height], [false, '33.33%', '33.33%']);
  assert.deepEqual(
    [...gauge.root.querySelectorAll('.lg-edge')].map((edge) => edge.textContent),
    ['255', '165']
  );
  show(210);
  // 210 Hz sits (345 - 210) / 270 = 50 % from the top.
  assert.deepEqual(read(gauge), {
    value: '210',
    cue: null,
    pill: 'inside your band',
    status: 'in',
    marker: '50%',
    overflow: null,
  });
  assert.equal(zone.hasAttribute('data-inside'), true);
  assert.equal(q(gauge, '.lg-target').hidden, true);
  assert.equal(q(gauge, '.lg-guide').style.top, '50%');
});

test('outside the band the edge to reach lights in the near or out color', () => {
  const { gauge, show } = pitchGauge({ low: 165, high: 255 });
  show(160);
  const target = q(gauge, '.lg-target');
  // 160 Hz is 5 Hz under 165, inside the near reach down to 155.74 Hz; the low edge is at 66.67 %.
  assert.deepEqual(
    [read(gauge).pill, target.hidden, target.style.top, target.getAttribute('data-status')],
    ['near your band, 5 Hz under', false, '66.67%', 'near']
  );
  assert.equal(q(gauge, '.lg-zone').hasAttribute('data-inside'), false);
  show(300);
  // 300 Hz is 45 Hz over 255, past the near reach (270.16 Hz): the high edge at 33.33 % in the out color.
  assert.deepEqual(
    [read(gauge).pill, target.style.top, target.getAttribute('data-status')],
    ['45 Hz over your band', '33.33%', 'out']
  );
});

test('600 and 900 Hz both pin to the top and each keeps its own number', () => {
  const { gauge, show } = pitchGauge({ low: 165, high: 255 });
  show(600);
  assert.deepEqual(read(gauge), {
    value: '600',
    cue: 'above the scale',
    pill: '345 Hz over your band',
    status: 'out',
    marker: '0%',
    overflow: 'over',
  });
  show(900);
  assert.deepEqual(read(gauge), {
    value: '900',
    cue: 'above the scale',
    pill: '645 Hz over your band',
    status: 'out',
    marker: '0%',
    overflow: 'over',
  });
  show(30);
  assert.deepEqual(read(gauge), {
    value: '30',
    cue: 'below the scale',
    pill: '135 Hz under your band',
    status: 'out',
    marker: '100%',
    overflow: 'under',
  });
});

test('a narrow custom goal widens the gauge to its near boundary', () => {
  // 145-146 Hz: 145 / 2^(1/12) = 136.861775 and 146 * 2^(1/12) = 154.681612.
  const { gauge } = pitchGauge({ low: 145, high: 146 });
  const { min, max } = gauge.domain();
  assert.deepEqual([min.toFixed(6), max.toFixed(6)], ['136.861775', '154.681612']);
});

test('without a goal the gauge draws no zone, uses the fallback and says no band', () => {
  const { gauge, show } = pitchGauge(null);
  show(180);
  // The 80-280 fallback: 180 Hz is (280 - 180) / 200 = 50 % from the top.
  assert.deepEqual(read(gauge), {
    value: '180',
    cue: null,
    pill: 'no band',
    status: 'none',
    marker: '50%',
    overflow: null,
  });
  assert.equal(q(gauge, '.lg-zone').hidden, true);
  assert.equal(q(gauge, '.lg-target').hidden, true);
});

test('a moving contour freezes its own domain, draws no zone and places the marker in it', () => {
  // A glide prescribed 160-220 Hz with its tolerance: the envelope 150-230 Hz is the whole domain.
  const { gauge, show } = pitchGauge({ low: 150, high: 230 }, { low: 150, high: 230 });
  assert.deepEqual(gauge.domain(), { min: 150, max: 230 });
  assert.equal(q(gauge, '.lg-zone').hidden, true);
  show(190, { trace: 'M 0 50 L 86 50' });
  // 190 Hz is (230 - 190) / 80 = 50 % from the top.
  assert.equal(read(gauge).marker, '50%');
  assert.equal(gauge.root.querySelector('.lg-trace-line')!.getAttribute('d'), 'M 0 50 L 86 50');
  assert.equal(q(gauge, '.lg-target').hidden, true);
});

test('a live reference at 1100 Hz stays put while a 1200 Hz observation moves', () => {
  const gauge = liveGauge({ metric: 'resonance', name: 'Resonance (F1–F3)', ...hz });
  gauge.setScale({ band: null, near: null, contour: null, fallback: { min: 400, max: 1600 } });
  gauge.setReference(
    mark({
      source: 'live',
      median: 1100,
      lo: 1050,
      hi: 1150,
      task: { vowel: 'ee', step: 1 },
      pitchHz: 180,
    })
  );
  const reading = bandReading('resonance', 1200, null, 'Hz', {
    noBand: 'Live resonance is a rougher estimate, so it has no band.',
  });
  const at = (value: number) => gauge.render({ value, marker: value, reading, trace: '' });
  const line = q(gauge, '.lg-ref');
  // 1100 Hz is (1600 - 1100) / 1200 = 41.67 % from the top; 1200 Hz is 33.33 % and 1300 Hz 25 %.
  at(1200);
  assert.deepEqual([line.style.top, read(gauge).marker], ['41.67%', '33.33%']);
  at(1300);
  assert.deepEqual([line.style.top, read(gauge).marker], ['41.67%', '25%']);
  assert.equal(read(gauge).pill, 'Live resonance is a rougher estimate, so it has no band.');
  // The spread 1050-1150 Hz runs from 37.5 % to 45.83 %.
  const spread = q(gauge, '.lg-ref-spread');
  assert.deepEqual(
    [spread.hidden, spread.style.top, spread.style.height],
    [false, '37.5%', '8.33%']
  );
  assert.equal(
    q(gauge, '.lg-ref-label').textContent,
    '1100 Hz from a live snapshot on “ee” step 1.'
  );
});

const saved = {
  source: 'saved',
  recordId: 'ee',
  median: 1100,
  task: { vowel: 'ee', step: 1 },
  takenAt: 'Oct 1',
  audio: true,
  otherTask: false,
  microphone: 'same',
} as const;

test('no reference draws nothing, and a saved take without audio draws apart from a playable one', () => {
  const gauge = liveGauge({ metric: 'resonance', name: 'Resonance (F1–F3)', ...hz });
  gauge.setScale({ band: null, near: null, contour: null, fallback: { min: 400, max: 1600 } });
  const line = q(gauge, '.lg-ref');
  assert.deepEqual([line.hidden, q(gauge, '.lg-ref-label').hidden], [true, true]);
  gauge.setReference(mark(saved));
  assert.deepEqual(
    [line.hidden, line.getAttribute('data-variant'), q(gauge, '.lg-ref-spread').hidden],
    [false, 'saved', true]
  );
  gauge.setReference(mark({ ...saved, audio: false }));
  assert.deepEqual([line.hidden, line.getAttribute('data-variant')], [false, 'unavailable']);
  assert.equal(
    q(gauge, '.lg-ref-label').textContent,
    '1100 Hz from a saved take without audio on “ee” step 1.'
  );
  gauge.setReference(mark({ source: 'none' }));
  assert.equal(line.hidden, true);
});

function resonanceCmGauge() {
  return liveGauge({
    metric: 'resonance',
    name: 'Resonance (F1–F3)',
    numeral: (v) => (17500 / v).toFixed(1),
    unit: () => 'cm',
  });
}

test('a saved gauge mark uses the selected units and identifies a different task', () => {
  const gauge = resonanceCmGauge();
  const label = q(gauge, '.lg-ref-label');
  gauge.setReference(mark(saved));
  assert.equal(label.textContent, '15.9 cm from a saved take on “ee” step 1.');
  gauge.setReference(mark({ ...saved, source: 'exploration', otherTask: true }));
  assert.equal(
    label.textContent,
    '15.9 cm from a saved take on “ee” step 1, not your current task.'
  );
  gauge.setReference(mark({ ...saved, task: { vowel: null, step: null } }));
  assert.equal(label.textContent, '15.9 cm from a saved take outside a vowel chain.');
});

test('resonance is placed by canonical Hz and only then shown in cm', () => {
  // VTL cm = 17500 / Hz: 1000 Hz reads 17.5 cm.
  const gauge = resonanceCmGauge();
  gauge.setScale({ band: null, near: null, contour: null, fallback: { min: 400, max: 1600 } });
  gauge.render({
    value: 1000,
    marker: 1000,
    reading: bandReading('resonance', 1000, null, 'cm'),
    trace: '',
  });
  // 1000 Hz is (1600 - 1000) / 1200 = 50 % from the top whatever the unit on show.
  assert.deepEqual(
    [read(gauge).value, q(gauge, '.lg-unit').textContent, read(gauge).marker],
    ['17.5', 'cm', '50%']
  );
});

test('idle hides the marker, guide, target and spread and empties the number and the pill', () => {
  const { gauge, show } = pitchGauge({ low: 165, high: 255 });
  show(300, { spread: { low: 280, high: 320 }, center: 290 });
  assert.deepEqual(
    ['.lg-marker', '.lg-guide', '.lg-target', '.lg-spread', '.lg-center'].map(
      (s) => q(gauge, s).hidden
    ),
    [false, false, false, false, false]
  );
  gauge.idle({ armed: true });
  assert.deepEqual(
    ['.lg-marker', '.lg-guide', '.lg-target', '.lg-spread', '.lg-center'].map(
      (s) => q(gauge, s).hidden
    ),
    [true, true, true, true, true]
  );
  assert.deepEqual([read(gauge).value, read(gauge).pill, read(gauge).status], ['', '', 'none']);
});

test('the pill names a new state only after it has held for 150 ms', () => {
  const { gauge, frame } = pitchGauge({ low: 165, high: 255 });
  gauge.render(frame(210, { atMs: 0 }));
  gauge.render(frame(210, { atMs: 150 }));
  assert.deepEqual([read(gauge).pill, read(gauge).status], ['inside your band', 'in']);
  // 300 Hz is out; 149 ms later it is still the pending state, so the pill keeps "inside" and the
  // number keeps the 210 Hz it describes.
  gauge.render(frame(300, { atMs: 1000 }));
  gauge.render(frame(300, { atMs: 1149 }));
  assert.deepEqual(
    [read(gauge).value, read(gauge).pill, read(gauge).status],
    ['210', 'inside your band', 'in']
  );
  // A flicker back to the band and out again restarts the wait.
  gauge.render(frame(210, { atMs: 1160 }));
  gauge.render(frame(300, { atMs: 1200 }));
  gauge.render(frame(300, { atMs: 1340 }));
  assert.equal(read(gauge).pill, 'inside your band');
  gauge.render(frame(300, { atMs: 1350 }));
  assert.deepEqual([read(gauge).pill, read(gauge).status], ['45 Hz over your band', 'out']);
});

test("during a fast pitch change the pill's distance is always the number's", () => {
  const { gauge, frame } = pitchGauge({ low: 165, high: 255 });
  // 109 Hz held for 200 ms ("56 Hz under your band"), then a glide up into the band to 175 Hz, a
  // frame every 20 ms. Each rendered frame's pill must describe the number on show: for a number
  // under 165 Hz, "N Hz under your band" with N = 165 - number (near when within 1 ST of the edge,
  // 165 * 2^(-1/12) = 155.7 Hz), and "inside your band" for a number from 165 to 255 Hz.
  const glide = [
    ...Array(10).fill(109),
    118,
    127,
    136,
    145,
    152,
    158,
    163,
    168,
    172,
    ...Array(12).fill(175),
  ];
  const seen: string[] = [];
  glide.forEach((hz, i) => {
    gauge.render(frame(hz, { atMs: i * 20 }));
    const { value, pill } = read(gauge);
    const shown = Number(value);
    if (pill === '') return;
    const expected =
      shown >= 165
        ? 'inside your band'
        : shown >= 155.7
          ? `near your band, ${165 - shown} Hz under`
          : `${165 - shown} Hz under your band`;
    assert.equal(pill, expected, `frame ${i} at ${hz} Hz shows ${value} Hz`);
    seen.push(`${value} ${pill}`);
  });
  // The 150 ms hold still applies: the first eight frames (0-140 ms) show 109 Hz with no state yet.
  assert.equal(seen.length, glide.length - 8);
  assert.equal(seen[0], '109 56 Hz under your band');
  assert.equal(seen.at(-1), '175 inside your band');
});

test('a silent frame dims the held number and pill and never shows 0', () => {
  const { gauge, show } = pitchGauge({ low: 165, high: 255 });
  show(210);
  gauge.unvoiced({ trace: 'M 0 50 L 80 50' });
  assert.deepEqual(
    [read(gauge).value, read(gauge).pill, gauge.root.getAttribute('data-voiced')],
    ['210', 'inside your band', 'false']
  );
  assert.equal(gauge.root.querySelector('.lg-trace-line')!.getAttribute('d'), 'M 0 50 L 80 50');
  show(220);
  assert.deepEqual([read(gauge).value, gauge.root.getAttribute('data-voiced')], ['220', 'true']);
});

test('"now" sits at 86 % for free practice and at 62 % for a moving contour', () => {
  const free = pitchGauge({ low: 165, high: 255 }).gauge;
  assert.deepEqual([free.nowX(), free.root.style.getPropertyValue('--lg-now')], [86, '86%']);
  const contour = pitchGauge({ low: 150, high: 230 }, { low: 150, high: 230 }).gauge;
  assert.deepEqual([contour.nowX(), contour.root.style.getPropertyValue('--lg-now')], [62, '62%']);
});

test('a contour frame draws its ribbon and marks it while the voice is on the path', () => {
  const { gauge, show } = pitchGauge({ low: 150, high: 230 }, { low: 150, high: 230 });
  show(190, {
    ribbon: { area: 'M 0 40 L 100 40 L 100 60 L 0 60 Z', center: 'M 0 50 L 100 50', inside: true },
  });
  const area = gauge.root.querySelector('.lg-ribbon')!;
  assert.deepEqual(
    [area.getAttribute('d'), area.hasAttribute('data-inside')],
    ['M 0 40 L 100 40 L 100 60 L 0 60 Z', true]
  );
  assert.equal(gauge.root.querySelector('.lg-ribbon-center')!.getAttribute('d'), 'M 0 50 L 100 50');
  show(229, {
    ribbon: { area: 'M 0 40 L 100 40 L 100 60 L 0 60 Z', center: 'M 0 50 L 100 50', inside: false },
  });
  assert.equal(area.hasAttribute('data-inside'), false);
  gauge.idle({ armed: false });
  assert.equal(area.getAttribute('d'), '');
});

test('the gauge is idle at rest, armed from Start, and live from its first number', () => {
  const { gauge, frame, show } = pitchGauge({ low: 165, high: 255 });
  const phase = () => gauge.root.getAttribute('data-phase');
  assert.deepEqual(
    [phase(), q(gauge, '.lg-placeholder').textContent, q(gauge, '.lg-name__label').textContent],
    ['idle', '– – –', 'Pitch']
  );
  gauge.idle({ armed: true });
  assert.equal(phase(), 'armed');
  // A frame with nothing heard yet keeps it armed.
  gauge.render(frame(210, { value: null, marker: null, atMs: 0 }));
  assert.deepEqual([phase(), read(gauge).value], ['armed', '']);
  show(210);
  assert.deepEqual(
    [phase(), read(gauge).value, read(gauge).pill],
    ['live', '210', 'inside your band']
  );
  gauge.idle({ armed: false });
  assert.equal(phase(), 'idle');
});

test("the name row carries the host's Explain control and the notes sit between the readout and the plot", () => {
  const explain = document.createElement('button');
  const note = document.createElement('p');
  const gauge = liveGauge({
    metric: 'resonance',
    name: 'Resonance (F1–F3)',
    ...hz,
    explain,
    notes: [note],
  });
  assert.equal(q(gauge, '.lg-name__label').textContent, 'Resonance (F1–F3)');
  assert.equal(explain.parentElement, q(gauge, '.lg-name'));
  const parts = [...gauge.root.children];
  assert.deepEqual(
    [
      parts.indexOf(q(gauge, '.va-gauge__readout')),
      parts.indexOf(note),
      parts.indexOf(q(gauge, '.lg-plot')),
    ],
    [1, 2, 3]
  );
});
