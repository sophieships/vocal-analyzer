import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import '../web_golden/worker-url.mjs';
import type { TranscriptRow } from '../../web/app/studio/transcript-rows-logic';
import { makeTimeline } from './analysis-report-fixture';
import { makeRowWord } from './transcript-fixture';

/*
 * The timeline at Phrase fits the transcript row being played (STUDIO.md, Reading item 5): it
 * opens on the first row even when the take starts with silence, stands still while the row
 * plays, turns to the next row in the gap before it, and − or + leave fitting until Phrase is
 * pressed again. The renderer runs in jsdom with a stub drawing context.
 */

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const page: { window: Window & Pick<typeof globalThis, 'DOMRect'> } = new JSDOM('', {
  url: 'http://localhost/',
});
if (typeof window === 'undefined') Object.assign(globalThis, { window: page.window });

// A take silent for its first 28 s.
const rows: TranscriptRow[] = [
  {
    kind: 'phrase',
    start: 28,
    end: 31,
    inBand: 0.3,
    words: [
      makeRowWord({ text: 'Moon,', start: 28, end: 28.6, outside: false }),
      makeRowWord({ text: 'mean,', start: 29, end: 29.5, outside: false }),
      makeRowWord({ text: 'Monday', start: 30, end: 31, outside: false }),
    ],
  },
  {
    kind: 'phrase',
    start: 34,
    end: 41,
    inBand: 0.5,
    words: [makeRowWord({ text: 'Mountain', start: 34, end: 35, outside: false })],
  },
];

async function renderer() {
  const { TimelineRenderer } = await import('../../web/app/studio/timeline');
  const ctx = new Proxy(
    {},
    {
      get: (_t, name) =>
        name === 'measureText' ? (text: string) => ({ width: String(text).length * 7 }) : () => {},
    }
  );
  const canvas = page.window.document.createElement('canvas');
  Object.defineProperty(canvas, 'getContext', { value: () => ctx });
  canvas.getBoundingClientRect = () => new page.window.DOMRect(0, 0, 600, 0);
  const timeline = new TimelineRenderer(canvas);
  const states: Array<{ zoom: string | null; caption: string }> = [];
  timeline.onView((state) => states.push(state));
  timeline.setData(
    makeTimeline({
      duration: 340,
      pitch_contour: [
        [29, 180],
        [35, 190],
      ],
    }),
    null,
    {}
  );
  timeline.setZoomMode('phrase');
  timeline.setRows(rows);
  return { timeline, states };
}

const view = (timeline: { viewStart: number; viewEnd: number }) => [
  timeline.viewStart,
  timeline.viewEnd,
];

test('a take that opens on silence shows its first row at 0:00', async () => {
  const { timeline, states } = await renderer();
  assert.deepEqual(view(timeline), [27.5, 31.5]);
  assert.equal(states.at(-1)?.caption, 'Phrase 1, 0:28 to 0:31');
  assert.equal(states.at(-1)?.zoom, 'phrase');
});

test('the view stands still while its row plays and turns to the next row in the gap', async () => {
  const { timeline } = await renderer();
  timeline.setCursorTime(28.2);
  const grid = JSON.stringify(timeline.sampled);
  timeline.setCursorTime(30.9);
  assert.deepEqual(view(timeline), [27.5, 31.5], 'no pan inside the row');
  assert.equal(JSON.stringify(timeline.sampled), grid, 'no re-sampling inside the row');
  timeline.setCursorTime(31.4);
  assert.deepEqual(view(timeline), [27.5, 31.5], 'the row stays through its half-second pad');
  timeline.setCursorTime(32);
  assert.deepEqual(view(timeline), [33.5, 41.5], 'in the gap the next row is in view');
});

test('− and + leave fitting; Phrase fits again', async () => {
  const { timeline, states } = await renderer();
  timeline.setCursorTime(36);
  assert.equal(timeline.zoomBy(-1), null, 'neither shortcut shows pressed');
  assert.equal(timeline.viewEnd - timeline.viewStart, 12, 'the 8 s row view widened by 1.5');
  timeline.setCursorTime(38);
  assert.equal(timeline.viewStart, 32, 'the zoomed view follows the playhead');
  assert.equal(states.at(-1)?.caption, 'Phrase 2, 0:34 to 0:41');
  assert.equal(timeline.setZoomMode('phrase'), 'phrase');
  assert.deepEqual(view(timeline), [33.5, 41.5]);
});
