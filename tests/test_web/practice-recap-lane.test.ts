// The recap's "Pitch through the take" (web/app/practice/recap-lane.ts): the trace drawn with its
// gaps, the band as a strip with its edges labeled, the time axis, the thinning to one point per
// 2 px and the sentence on where the take sat against the band.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { lanePoints, laneSentence, recapLane } from '../../web/app/practice/recap-lane';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const dom = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, { window: dom.window, document: dom.window.document });

const band = { low: 165, high: 255 };
const axisOf = (lane: HTMLElement) =>
  [...lane.querySelectorAll('.va-recap__lane-axis span')].map((span) => span.textContent);
const repeat = (value: number | null, count: number) => Array<number | null>(count).fill(value);

test('a trace with two gaps draws three runs, the last one sample long', () => {
  // Eight samples on a 400 px plot keep one point each, 50 px apart. The domain runs from the band's
  // 165 (under the trace's lowest, 180) to its 255 (over its highest, 220), padded by 9 Hz each
  // side: 156 to 264 Hz, so 200 Hz sits at 100 − 44 / 108 × 100 = 59.3 of the plot's 100 units.
  const lane = recapLane([200, 210, null, null, 190, 180, null, 220], band, 'your band', 4, 400)!;
  assert.equal(
    lane.querySelector('.va-recap__lane-trace')!.getAttribute('d'),
    'M 0.0 59.3 L 50.0 50.0 M 200.0 68.5 L 250.0 77.8 M 350.0 40.7 L 350.0 40.7'
  );
});

test('the band strip spans the plot between the band edges, labeled in Hz', () => {
  const lane = recapLane([200, 210, null, null, 190, 180, null, 220], band, 'your band', 4, 400)!;
  const fill = lane.querySelector('.va-band-lane__fill')!;
  // 255 Hz sits at 100 − 99 / 108 × 100 = 8.33 and 165 Hz at 100 − 9 / 108 × 100 = 91.67.
  assert.equal(fill.getAttribute('x'), '0');
  assert.equal(fill.getAttribute('width'), '400');
  assert.equal(Number(fill.getAttribute('y')).toFixed(2), '8.33');
  assert.equal(Number(fill.getAttribute('height')).toFixed(2), '83.33');
  const edges = [...lane.querySelectorAll<HTMLElement>('.va-recap__lane-edge')];
  assert.deepEqual(
    edges.map((edge) => edge.textContent),
    ['255 Hz', '165 Hz']
  );
  assert.deepEqual(
    edges.map((edge) => edge.style.top),
    ['8.33%', '91.67%']
  );
});

test('a four-second take on 400 px marks every second, the last at the right end', () => {
  const lane = recapLane([200, 210, 190, 180], band, 'your band', 4, 400)!;
  assert.deepEqual(axisOf(lane), ['0:00', '0:01', '0:02', '0:03', '0:04']);
  const spans = [...lane.querySelectorAll<HTMLElement>('.va-recap__lane-axis span')];
  assert.deepEqual(
    spans.map((span) => span.style.left),
    ['0%', '25%', '50%', '75%', '100%']
  );
  assert.deepEqual(
    spans.map((span) => span.hasAttribute('data-end')),
    [false, false, false, false, true]
  );
});

test('an 8 s take on 1000 px drops the half-second next to each end-aligned label', () => {
  // Half-second ticks fall 62.5 px apart. "0:00.0" is left-aligned and "0:08.0" right-aligned, so the
  // ticks at 62.5 px from either end would sit half a label nearer them than 60 px; the ticks at
  // 125 px from either end are the first ones kept.
  const lane = recapLane(repeat(200, 80), band, 'your band', 8, 1000)!;
  assert.deepEqual(axisOf(lane), [
    '0:00.0',
    '0:01.0',
    '0:01.5',
    '0:02.0',
    '0:02.5',
    '0:03.0',
    '0:03.5',
    '0:04.0',
    '0:04.5',
    '0:05.0',
    '0:05.5',
    '0:06.0',
    '0:06.5',
    '0:07.0',
    '0:08.0',
  ]);
  const spans = [...lane.querySelectorAll<HTMLElement>('.va-recap__lane-axis span')];
  assert.deepEqual(
    [spans[0].style.left, spans[1].style.left, spans[13].style.left, spans[14].style.left],
    ['0%', '12.5%', '87.5%', '100%']
  );
  assert.equal(spans[14].hasAttribute('data-end'), true);
});

test('a 5:40 take marks every 30 s on a 1034 px plot and every minute after the first on a 358 px one', () => {
  const trace = repeat(200, 3400);
  // 1034 px: 30 s ticks 91.2 px apart, so the neighbors of "0:00" and the right-aligned "5:30" stay.
  assert.deepEqual(axisOf(recapLane(trace, band, 'your band', 340, 1034)!), [
    '0:00',
    '0:30',
    '1:00',
    '1:30',
    '2:00',
    '2:30',
    '3:00',
    '3:30',
    '4:00',
    '4:30',
    '5:00',
    '5:30',
  ]);
  // 358 px: minute ticks 63.2 px apart; "1:00" sits under 90 px from the left-aligned "0:00".
  assert.deepEqual(axisOf(recapLane(trace, band, 'your band', 340, 358)!), [
    '0:00',
    '2:00',
    '3:00',
    '4:00',
    '5:00',
  ]);
});

test('a long trace thins to one point per 2 px, each the median of its run, a silent run a gap', () => {
  // 1000 samples valued 0 to 999 on 100 px: 50 runs of 20, each run's median its 11th sample
  // (20k + 10); samples 100 to 119 are silent, so the sixth run is a gap. One trailing null closes it.
  const trace: Array<number | null> = Array.from({ length: 1000 }, (_, i) =>
    i >= 100 && i < 120 ? null : i
  );
  const points = lanePoints(trace, 100);
  assert.equal(points.length, 51);
  assert.deepEqual(
    [points[0], points[1], points[4], points[5], points[6], points[49], points[50]],
    [10, 30, 90, null, 130, 990, null]
  );
});

test('a trace shorter than the plot keeps every sample', () => {
  assert.deepEqual(lanePoints([200, null, 210], 400), [200, null, 210, null]);
});

test('with no band the lane has no strip, no edge labels and no sentence', () => {
  const lane = recapLane([200, 210, 190], null, 'your band', 3, 400)!;
  assert.equal(lane.querySelector('.va-band-lane'), null);
  assert.equal(lane.querySelector('.va-recap__lane-edge'), null);
  assert.equal(lane.querySelector('.va-caption'), null);
  assert.equal(lane.querySelector('h2')!.textContent, 'Pitch through the take');
});

test('a take with no pitch has no lane', () => {
  assert.equal(recapLane([null, null], band, 'your band', 2, 400), null);
});

test('the sentence says how much of the take sat inside the band and on which sides the rest fell', () => {
  const sentence = (inside: number, under: number, over: number) =>
    laneSentence(
      [...repeat(200, inside), ...repeat(150, under), ...repeat(300, over), null],
      band,
      'your band'
    );
  assert.equal(sentence(10, 0, 0), 'Inside your band for most of the take.');
  assert.equal(sentence(8, 2, 0), 'Inside your band for most of the take, under it now and then.');
  assert.equal(sentence(8, 0, 2), 'Inside your band for most of the take, over it now and then.');
  assert.equal(
    sentence(8, 1, 1),
    'Inside your band for most of the take, under and over it now and then.'
  );
  assert.equal(sentence(5, 0, 5), 'Inside your band about half the time, over it for the rest.');
  assert.equal(
    sentence(5, 2, 3),
    'Inside your band about half the time, under and over it for the rest.'
  );
  // Half reaches from 40 to 60 of 100; 61 to 74 is more than half, and 75 is most.
  assert.equal(sentence(40, 0, 60), 'Inside your band about half the time, over it for the rest.');
  assert.equal(sentence(60, 0, 40), 'Inside your band about half the time, over it for the rest.');
  for (const inside of [61, 74])
    assert.equal(
      sentence(inside, 0, 100 - inside),
      'Inside your band more than half the time, over it for the rest.'
    );
  assert.equal(sentence(75, 0, 25), 'Inside your band for most of the take, over it now and then.');
  // One value in ten of the rest is under: the rest is mostly over.
  assert.equal(
    sentence(10, 1, 9),
    'Inside your band about half the time, mostly over it for the rest.'
  );
  assert.equal(sentence(2, 8, 0), 'Under your band for most of the take, inside it at times.');
  assert.equal(sentence(2, 0, 8), 'Over your band for most of the take, inside it at times.');
  assert.equal(
    sentence(2, 4, 4),
    'Under and over your band for most of the take, inside it at times.'
  );
  assert.equal(laneSentence([200], null, 'your band'), null);
});

test('only a take with every value on one side is said to sit there throughout', () => {
  const sentence = (inside: number, under: number, over: number) =>
    laneSentence(
      [...repeat(200, inside), ...repeat(150, under), ...repeat(300, over)],
      band,
      'your band'
    );
  assert.equal(sentence(0, 10, 0), 'Under your band throughout.');
  assert.equal(sentence(0, 0, 10), 'Over your band throughout.');
  assert.equal(sentence(0, 5, 5), 'Under and over your band, never inside it.');
  assert.equal(sentence(0, 9, 1), 'Under your band for most of the take, over it at times.');
  assert.equal(sentence(1, 19, 0), 'Under your band for most of the take, inside it at times.');
});

test("an exercise's own range is named as its target", () => {
  assert.equal(
    laneSentence([200, 200, 200, 300], band, 'the target'),
    'Inside the target for most of the take, over it now and then.'
  );
});
