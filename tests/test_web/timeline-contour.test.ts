import assert from 'node:assert/strict';
import test from 'node:test';
import { place } from '../../web/app/components/band-domain';
import { drawContour } from '../../web/app/studio/timeline-draw';
import { laneDomain } from '../../web/app/studio/timeline-view';

/*
 * A contour that runs beyond its lane's axis (RECORDINGS-COMPONENTS.md, Timeline): the stretch held at the lane's edge is a dashed line, 4 px dashes 4 px apart, and the
 * rest of the contour stays solid. The context records each call with the dash pattern current.
 */

type Call = [string, number[], number[]];

function recorder() {
  const calls: Call[] = [];
  let dash: number[] = [];
  const ctx = new Proxy<Partial<CanvasRenderingContext2D>>(
    {},
    {
      get: (_t, name: string) =>
        name === 'setLineDash'
          ? (pattern: number[]) => {
              dash = pattern;
            }
          : (...args: number[]) => {
              calls.push([name, args, dash]);
            },
      set: () => true,
    }
  );
  return { ctx: ctx as CanvasRenderingContext2D, calls };
}

/** The path calls between beginPath and stroke, one list per stroke, with the dash it was stroked with. */
function strokes(calls: Call[]) {
  const out: Array<{ dash: number[]; path: Array<[string, number[]]> }> = [];
  let path: Array<[string, number[]]> = [];
  for (const [name, args, dash] of calls) {
    if (name === 'beginPath') path = [];
    else if (name === 'stroke') out.push({ dash, path });
    else if (name !== 'save' && name !== 'restore' && name !== 'clip' && name !== 'rect')
      path.push([name, args]);
  }
  return out;
}

test('the resonance band 1175-1300 Hz gives an axis of 1050-1425 Hz', () => {
  // The band plus one band width (125 Hz) on each side.
  assert.deepEqual(laneDomain({ low: 1175, high: 1300 }, [1000, 1250]), { min: 1050, max: 1425 });
});

test('values under the axis draw a dashed stretch along the foot between two solid stretches', () => {
  // A 100 px lane at y 0; buckets 1 s apart at x 50, 150, 250, 350. 1250 Hz sits 200/375 of the
  // way up: y = 100 - 53.33 = 46.67. 1000 and 1020 Hz are under 1050, so both are held at the foot
  // (y 100). The solid path curves from 1250 down to the foot at x 150; the dashed stretch runs
  // along the foot from x 150 to x 250; the solid path rises again from x 250.
  const domain = { min: 1050, max: 1425 };
  const at = (v: number) => {
    const p = place(v, domain);
    return { y: 100 - p.fraction * 100, overflow: p.overflow };
  };
  const { ctx, calls } = recorder();
  drawContour(
    ctx,
    400,
    { y: 0, h: 100, label: 'Resonance' },
    { step: 1, values: [1250, 1000, 1020, 1250] },
    0,
    3,
    (t) => t * 100,
    at,
    '#c90'
  );
  const round = (path: Array<[string, number[]]>) =>
    path.map(([name, args]) => [name, args.map((a) => Math.round(a * 100) / 100)]);
  const drawn = strokes(calls).map((s) => ({ dash: s.dash, path: round(s.path) }));
  assert.deepEqual(drawn, [
    {
      dash: [],
      path: [
        ['moveTo', [50, 46.67]],
        ['quadraticCurveTo', [50, 46.67, 100, 73.33]],
        ['lineTo', [150, 100]],
        ['moveTo', [250, 100]],
        ['quadraticCurveTo', [250, 100, 300, 73.33]],
      ],
    },
    {
      dash: [4, 4],
      path: [
        ['moveTo', [150, 100]],
        ['lineTo', [250, 100]],
      ],
    },
  ]);
});

test('a contour inside its axis has no dashed stretch', () => {
  const domain = { min: 1050, max: 1425 };
  const at = (v: number) => {
    const p = place(v, domain);
    return { y: 100 - p.fraction * 100, overflow: p.overflow };
  };
  const { ctx, calls } = recorder();
  drawContour(
    ctx,
    400,
    { y: 0, h: 100, label: 'Resonance' },
    { step: 1, values: [1250, 1100, 1200] },
    0,
    2,
    (t) => t * 100,
    at,
    '#c90'
  );
  assert.deepEqual(
    strokes(calls).filter((s) => s.dash.length && s.path.length),
    []
  );
});
