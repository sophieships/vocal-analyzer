"""Node-driven unit tests for the timeline's pure logic.

Covers the load-bearing pieces the DOM golden boots but doesn't assert: the
fixed-grid sample cache that keeps long recordings cheap AND panning
flicker-free (a pan translates precomputed points, never re-buckets them), the
span view the Phrase/Full shortcuts and the Zoom out/in buttons set, and the
lane/band/axis helpers. The palette's colour helpers are
test_timeline_palette_helpers_js.py. Instantiates TimelineRenderer with canvas/window
stubs (no jsdom), loading the real timeline-math.ts alongside. Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

TIMELINE_JS = Path("web/app/studio/timeline.ts")
WORKER_URL_HOOKS = Path(__file__).parents[1] / "web_golden" / "worker-url.mjs"
TIMELINE_MATH_JS = Path("web/app/studio/timeline-math.ts")

HARNESS = r"""
const fs = require('fs');
const assert = require('assert');
const [mathPath, p] = process.argv.slice(2);

global.window = {
  location: { origin: "http://localhost" },
  devicePixelRatio: 1, addEventListener: function () {},
};
const { TimelineRenderer } = require(require("path").resolve(p));
const palette = require(process.cwd() + "/web/app/studio/timeline-palette.ts");
const { prefs } = require(process.cwd() + "/web/app/prefs.ts");
const { PHRASE_SECONDS, MIN_SPAN_SECONDS } = require(
  process.cwd() + "/web/app/studio/timeline-view.ts");

function noop() {}
// 9px monospace: about 5.4 px per character.
const measureText = (text) => ({ width: String(text).length * 5.4 });
const ctxStub = new Proxy({}, { get: (_t, name) => (name === 'measureText' ? measureText : noop) });
const canvas = {
  getContext: () => ctxStub,
  getBoundingClientRect: () => ({ width: 0, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
};
const tr = new TimelineRenderer(canvas);

// _visibleBuckets: the visible slice of a fixed grid, padded one bucket each
// side (strokes run off the clipped plot edge), clamped to the grid bounds.
tr.viewStart = 1.0;
tr.viewEnd = 2.0;
assert.deepStrictEqual(tr._visibleBuckets(0.5, 10), { k0: 1, k1: 5 });
tr.viewStart = 0;
tr.viewEnd = 100;
assert.deepStrictEqual(tr._visibleBuckets(0.5, 4), { k0: 0, k1: 3 }, 'clamped to grid');

// The view: without transcript rows Phrase is a 12 s span that follows the playhead (with rows it
// fits the row: timeline-fit.test.ts); Full spans the whole recording.
tr.duration = 120;
tr.cursorTime = 60;
assert.strictEqual(tr.setZoomMode('phrase'), 'phrase');
assert.strictEqual(tr.viewEnd - tr.viewStart, PHRASE_SECONDS, 'phrase window width');
assert.ok(tr.viewStart < 60 && tr.viewEnd > 60, 'phrase window contains the cursor');
// The window clamps at the start and end of the recording (this runs every
// frame during playback, so the clamp is load-bearing).
tr.setCursorTime(0);
assert.strictEqual(tr.viewStart, 0, 'clamp at start: no negative viewStart');
assert.strictEqual(tr.viewEnd, PHRASE_SECONDS, 'clamp at start: full window');
tr.setCursorTime(120);
assert.strictEqual(tr.viewEnd, 120, 'clamp at end: no overscroll past duration');
assert.strictEqual(tr.viewStart, 120 - PHRASE_SECONDS, 'clamp at end: full window');
assert.strictEqual(tr.setZoomMode('full'), 'full');
assert.strictEqual(tr.viewStart, 0);
assert.strictEqual(tr.viewEnd, 120, 'full spans the recording');
// Zoom out and Zoom in step the span by 1.5 from wherever it is; Full shows pressed only at
// the whole take, and Phrase stops showing pressed so it can be pressed to fit again.
tr.setZoomMode('phrase');
assert.strictEqual(tr.zoomBy(1), null);
assert.strictEqual(tr.viewEnd - tr.viewStart, 8, 'Zoom in narrows 12 s to 8 s');
tr.zoomBy(-1); tr.zoomBy(-1);
assert.strictEqual(tr.viewEnd - tr.viewStart, 18, 'Zoom out widens back past 12 s to 18 s');
for (let i = 0; i < 10; i++) tr.zoomBy(1);
assert.strictEqual(tr.viewEnd - tr.viewStart, MIN_SPAN_SECONDS, 'Zoom in stops at 4 s');
let zoom = 'phrase';
for (let i = 0; i < 20; i++) zoom = tr.zoomBy(-1);
assert.strictEqual(zoom, 'full', 'Zoom out reaches the whole take');
assert.deepStrictEqual([tr.viewStart, tr.viewEnd], [0, 120]);
// Short recordings ignore the Phrase span.
tr.duration = 5;
tr.setZoomMode('phrase');
assert.strictEqual(tr.viewEnd, 5, 'short recording shows in full even at Phrase');

// layoutAxisLabels: first (priority) label wins, later colliding labels hide
// (UX review V1 — the 165/155 stack). Gridlines are unaffected; only `show`
// drives label drawing.
const layout = require(process.cwd() + "/web/app/studio/timeline-math.ts").layoutAxisLabels;
const identity = (v) => v;
const placed = layout([165, 255, 90, 160], identity, 11);
assert.strictEqual(placed[0].show, true, 'priority label always shows');
assert.strictEqual(placed[1].show, true, 'distant label shows');
assert.strictEqual(placed[2].show, true, 'distant label shows');
assert.strictEqual(placed[3].show, false, '160 hides within 11px of 165');
assert.strictEqual(placed[3].y, 160, 'hidden label still carries its position');
assert.deepStrictEqual(
  layout([100, 200], identity, 11).map((l) => l.show),
  [true, true],
  'no collision -> all labels show'
);
assert.deepStrictEqual(layout([], identity, 11), [], 'empty ticks -> empty layout');
assert.deepStrictEqual(layout(null, identity, 11), [], 'null ticks -> empty layout');

// _laneBand: only the person's resolved band shades a lane (Settings overrides and
// non-feminine profiles move the shading); the reference bands set the scale alone.
const ranges = { feminine: { low: 165, high: 255 }, masculine: { low: 90 } };
assert.deepStrictEqual(tr._laneBand({ low: 145, high: 175 }), { low: 145, high: 175 });
assert.strictEqual(tr._laneBand(null), null);
assert.strictEqual(tr._laneBand({ low: 145, high: null }), null, 'incomplete target: no shading');

// setData threads targets through and starts the recording with no rows; setRows hands them in
// (the real math module is loaded).
tr._resize = function () {};
tr.render = function () {};
const rows = [{ kind: 'phrase', start: 0, end: 1, words: [], inBand: 1 }];
tr.setData(
  { duration: 10, pitch_contour: [], formant_tracks: [] },
  null,
  ranges,
  { pitch: { low: 145, high: 175 } },
);
assert.deepStrictEqual(tr.targets, { pitch: { low: 145, high: 175 } });
tr.setRows(rows);
assert.strictEqual(tr.rows, rows);
tr.setData({ duration: 10, pitch_contour: [], formant_tracks: [] }, null, ranges);
assert.strictEqual(tr.targets, null, 'missing targets normalize to null');
assert.deepStrictEqual(tr.rows, [], 'a new recording starts with no rows');

// The anti-flicker invariant: the sample grids are built once per span at load
// (sized to the canvas width), and PANNING NEVER CHANGES THEM — a cursor move
// slides the view window only. Re-bucketing per frame against the sliding
// window is what made phrase mode shimmer.
const canvas2 = {
  getContext: () => ctxStub,
  getBoundingClientRect: () => ({ width: 400, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
};
const tr2 = new TimelineRenderer(canvas2);
tr2.setData(
  {
    duration: 60,
    pitch_contour: Array.from({ length: 120 }, (_, i) => [i / 2, 150 + (i % 7)]),
    formant_tracks: [[0, 400, 1500, 2400], [30, 450, 1500, 2500]],
  },
  [[0, 1000], [30, 1025]],
  ranges
);
assert.ok(tr2.sampled && tr2.sampled.pitch && tr2.sampled.disp && tr2.sampled.dispCm,
  'the grids at load');
const buckets = Math.max(2, Math.floor(400 / 3.5));
assert.ok(
  Math.abs(tr2.sampled.pitch.step - PHRASE_SECONDS / buckets) < 1e-12,
  'the grid step comes from the span, not the current view'
);
const framesBefore = JSON.stringify(tr2.sampled);
tr2.setCursorTime(20.0);
const viewAt20 = [tr2.viewStart, tr2.viewEnd];
tr2.setCursorTime(20.37); // a fraction of a bucket — the old code re-bucketed here
assert.strictEqual(JSON.stringify(tr2.sampled), framesBefore, 'pan does not re-sample');
assert.notDeepStrictEqual([tr2.viewStart, tr2.viewEnd], viewAt20, 'pan moves the view');
// A resize DOES rebuild (the grids are sized to the plot width).
canvas2.getBoundingClientRect = () => ({ width: 800, height: 0, left: 0, top: 0 });
tr2._resize();
assert.notStrictEqual(JSON.stringify(tr2.sampled), framesBefore, 'resize re-samples');
// A zoom rebuilds too: the grid follows the span.
const framesAt12 = JSON.stringify(tr2.sampled);
tr2.zoomBy(1);
const buckets800 = Math.max(2, Math.floor(800 / 3.5));
assert.ok(Math.abs(tr2.sampled.pitch.step - 8 / buckets800) < 1e-12, 'the grid follows the span');
tr2.setZoomMode('full');
assert.ok(Math.abs(tr2.sampled.pitch.step - 60 / buckets800) < 1e-12, 'Full grid spans the file');
tr2.setZoomMode('phrase');
assert.strictEqual(JSON.stringify(tr2.sampled), framesAt12, 'the same span rebuilds the same grid');

// The resonance lane paints: its contour rides the dispersion range's scale and,
// without a resonance band, the lane writes no numbers, because the reference
// bands set the scale only and never judge this estimator (#520). Render into a
// recording context and read back what landed in the lane.
const drawn = [];
const recordingCtx = new Proxy({}, {
  get: (_t, name) => (name === 'measureText'
    ? measureText
    : (...args) => { drawn.push([name, args]); }),
  set: (_t, name, value) => { drawn.push(['=' + name, [value]]); return true; },
});
const dispRange = {
  masculine: { low: 800, high: 1000 },
  androgynous: { low: 1000, high: 1050 },
  feminine: { low: 1050, high: 1300 },
};
const trDisp = new TimelineRenderer({
  getContext: () => recordingCtx,
  getBoundingClientRect: () => ({ width: 400, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
});
trDisp.setData(
  {
    duration: 12,
    pitch_contour: Array.from({ length: 240 }, (_, i) => [i / 20, 180]),
    formant_tracks: Array.from({ length: 240 }, (_, i) => [i / 20, 400, 1400, 2400]),
  },
  // (F3 - F1) / 2 = 1000 Hz throughout, so every contour vertex shares one y.
  Array.from({ length: 240 }, (_, i) => [i / 20, 1000]),
  { pitch: { masculine: { low: 90 }, androgynous: { low: 155 }, feminine: { low: 165, high: 255 } },
    formant_dispersion: dispRange }
);
const disp = trDisp.tracks.disp;
// Without a band the axis is the values drawn plus a tenth of their spread; a constant
// 1000 Hz has no spread, so the axis is 999..1001 Hz and the contour sits mid-lane.
const dispY = disp.y + disp.h / 2;
const contourYs = drawn.filter(([n]) => n === 'quadraticCurveTo').map(([, a]) => a[3]);
assert.ok(
  contourYs.filter((y) => Math.abs(y - dispY) < 1e-9).length > 1,
  'without a band the resonance lane scales to the values drawn'
);
const dispTexts = drawn
  .filter(([n, a]) => n === 'fillText' && a[2] >= disp.y - 20 && a[2] <= disp.y + disp.h + 20)
  .map(([, a]) => a[0]);
// The lane's name and edge numbers are drawn once, over the contour and the playhead.
assert.deepStrictEqual(dispTexts, ['Resonance (F1\u2013F3)', '1000 Hz', '1000 Hz'],
  'without a band the right edge names the highest and lowest value');
// The only fills in the lane are the patches under its name and numbers; a band strip spans
// the canvas.
const inDisp = (y) => y >= disp.y && y < disp.y + disp.h;
assert.strictEqual(
  drawn.filter(([n, a]) => n === 'fillRect' && inDisp(a[1]) && a[2] === trDisp.width).length,
  0,
  'the resonance lane shades no band'
);
// A resonance band among the targets changes nothing on the resonance lane: its contour is
// the F1 to F3 spacing, which the whole-recording band does not describe (#520), so the lane
// shades no strip and keeps naming its highest and lowest value, as Compare does.
drawn.length = 0;
trDisp.targets = { pitch: { low: 165, high: 255 }, resonance: { low: 1175, high: 1300 } };
trDisp.render();
assert.strictEqual(
  drawn.filter(([n, a]) => n === 'fillRect' && inDisp(a[1]) && a[2] === trDisp.width).length,
  0,
  'the resonance lane shades no band from the targets either'
);
assert.deepStrictEqual(
  drawn.filter(([n, a]) => n === 'fillText' && a[1] === 396
    && a[2] >= disp.y - 20 && a[2] <= disp.y + disp.h + 20).map(([, a]) => a[0]),
  ['1000 Hz', '1000 Hz'],
  'the resonance lane names its values, not the band edges'
);
const pitchLane = trDisp.tracks.pitch;
assert.strictEqual(
  drawn.filter(([n, a]) => n === 'fillRect' && a[1] >= pitchLane.y
    && a[1] < pitchLane.y + pitchLane.h && a[2] === trDisp.width).length,
  1,
  'the pitch lane still shades its band'
);

// A voice outside the reference bands stays on its own lanes: the resonance
// contour below the dispersion bands and the pitch contour above the pitch
// bands both widen their lane's scale instead of drawing over the lanes below
// or above (w375-studio-timeline review screenshot).
drawn.length = 0;
const trOut = new TimelineRenderer({
  getContext: () => recordingCtx,
  getBoundingClientRect: () => ({ width: 330, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
});
trOut.setData(
  {
    duration: 4.4,
    pitch_contour: Array.from({ length: 88 }, (_, i) => [i / 20, i < 44 ? 320 : 170]),
    formant_tracks: Array.from({ length: 88 }, (_, i) => [i / 20, 400, 1400, i < 44 ? 1600 : 2600]),
  },
  // (F3 - F1) / 2 = 600 Hz, then 1100 Hz.
  Array.from({ length: 88 }, (_, i) => [i / 20, i < 44 ? 600 : 1100]),
  { pitch: { masculine: { low: 90 }, androgynous: { low: 155 }, feminine: { low: 165, high: 255 } },
    formant_dispersion: dispRange }
);
// Contour vertices by stroke colour (the pitch and resonance colours differ).
const TLc = palette.TL;
const strokeYs = [];
let stroke = null;
for (const [name, args] of drawn) {
  if (name === '=strokeStyle') stroke = args[0];
  if (name === 'quadraticCurveTo') strokeYs.push([stroke, args[3]]);
}
for (const [lane, color] of [[trOut.tracks.pitch, TLc.pitch], [trOut.tracks.disp, TLc.disp]]) {
  const ys = strokeYs.filter(([c]) => c === color).map(([, y]) => y);
  assert.ok(ys.length > 10, `${lane.label} strokes a contour`);
  assert.ok(
    ys.every((y) => y >= lane.y && y <= lane.y + lane.h),
    `${lane.label} contour stays inside its lane: ${Math.min(...ys)}..${Math.max(...ys)}`
  );
}
// Time labels: none repeats and none runs past either edge of the canvas. A
// tick on the last frame used to be cut off at the right edge, and half-second
// ticks on a short view were labelled 0:00 0:00 0:01 0:01.
function timeLabelsFor(duration, width) {
  const calls = [];
  const ctx = new Proxy({}, {
    get: (_t, name) => (name === 'measureText'
      ? measureText
      : (...args) => { calls.push([name, args]); }),
    set: (_t, name, value) => { calls.push(['=' + name, [value]]); return true; },
  });
  const r = new TimelineRenderer({
    getContext: () => ctx,
    getBoundingClientRect: () => ({ width, height: 0, left: 0, top: 0 }),
    addEventListener: noop,
    style: {},
  });
  r.setData(
    { duration, pitch_contour: [[0, 180]], formant_tracks: [] },
    null,
    { pitch: dispRange, formant_dispersion: dispRange }
  );
  let align = 'start';
  const labels = [];
  for (const [name, args] of calls) {
    if (name === '=textAlign') align = args[0];
    if (name === 'fillText' && args[2] === r.totalHeight - 2) {
      const wText = measureText(args[0]).width;
      const left = align === 'center' ? args[1] - wText / 2
        : align === 'right' ? args[1] - wText : args[1];
      labels.push([args[0], left, wText]);
    }
  }
  return labels;
}
for (const [duration, width] of [[4, 330], [1.6, 900], [4.4, 330]]) {
  const labels = timeLabelsFor(duration, width);
  assert.ok(labels.length >= 3, `${duration}s at ${width}px: time axis labelled`);
  assert.strictEqual(
    new Set(labels.map((l) => l[0])).size, labels.length,
    `${duration}s at ${width}px: no repeated label in ${labels.map((l) => l[0])}`
  );
  for (const [label, left, wText] of labels) {
    assert.ok(
      left >= 0 && left + wText <= width,
      `${duration}s at ${width}px: ${label} fits (left ${left})`
    );
  }
}

// The resize handler rAF-gates a burst of `resize` events into ONE
// _resize()+render(). A drag-resize fires resize dozens of times/sec and each
// _rebuildSampled re-runs resampleToGrid + peakEnvelope over the whole file, so
// the coalescing is load-bearing. Build a renderer whose window captures the
// resize listener and controls requestAnimationFrame.
const rafCbs = [];
let resizeHandler = null;
const prevWindow = global.window;
const capturingWindow = {
  devicePixelRatio: 1,
  TimelineRenderer: prevWindow.TimelineRenderer,
  getComputedStyle: prevWindow.getComputedStyle,
  requestAnimationFrame: (cb) => { rafCbs.push(cb); return rafCbs.length; },
  addEventListener: (ev, fn) => { if (ev === 'resize') resizeHandler = fn; },
};
global.window = capturingWindow;
const trResize = new TimelineRenderer({
  getContext: () => ctxStub,
  getBoundingClientRect: () => ({ width: 0, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
});
global.window = prevWindow; // restore before anything else reads the global
assert.strictEqual(typeof resizeHandler, 'function', 'a resize handler is registered');

let resizeCalls = 0;
let renderCalls = 0;
trResize.data = { duration: 1 };
trResize._resize = () => { resizeCalls += 1; };
trResize.render = () => { renderCalls += 1; };
resizeHandler();
resizeHandler();
resizeHandler();
assert.strictEqual(rafCbs.length, 1, 'a burst of resizes requests a single frame');
assert.strictEqual(resizeCalls, 0, 'no rebuild until the frame runs');
rafCbs[0]();
assert.strictEqual(resizeCalls, 1, 'the frame rebuilds exactly once');
assert.strictEqual(renderCalls, 1, 'the frame repaints exactly once');
resizeHandler();
assert.strictEqual(rafCbs.length, 2, 'a later resize re-arms a fresh frame');

// A preferences change (a resonance-unit flip) repaints the canvas WITHOUT
// re-analyzing: the renderer subscribes to prefs.ts at construction and calls
// render() on notify (render() is cheap — no re-bucket). Capture that
// subscriber by replacing prefs.subscribe, then fire it.
let prefsCb = null;
const prevWindowG = global.window;
global.window = {
  devicePixelRatio: 1,
  TimelineRenderer: prevWindowG.TimelineRenderer,
  addEventListener: noop,

};
const originalSubscribe = prefs.subscribe;
prefs.subscribe = (fn) => { prefsCb = fn; };
const trPrefs = new TimelineRenderer({
  getContext: () => ctxStub,
  getBoundingClientRect: () => ({ width: 0, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
});
global.window = prevWindowG;
prefs.subscribe = originalSubscribe;
assert.strictEqual(typeof prefsCb, 'function', 'renderer subscribes to preference changes');
let prefsRenders = 0;
trPrefs.render = () => { prefsRenders += 1; };
trPrefs.data = null;
prefsCb();
assert.strictEqual(prefsRenders, 0, 'a preference change before any take loads does not paint');
trPrefs.data = { duration: 1 };
prefsCb();
assert.strictEqual(prefsRenders, 1, 'a preference change repaints the loaded take');

console.log('OK');
"""


@pytest.mark.requires_node
def test_timeline_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        [
            "node",
            "--import",
            "tsx",
            "--import",
            str(WORKER_URL_HOOKS),
            str(harness),
            str(TIMELINE_MATH_JS),
            str(TIMELINE_JS),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
