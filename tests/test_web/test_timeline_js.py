"""Node-driven unit tests for the timeline's pure logic.

Covers the load-bearing pieces the DOM golden boots but doesn't assert: the
per-frame formant-dispersion derivation, the fixed-grid sample caches that
keep long recordings cheap AND phrase-mode panning flicker-free (panning must
translate precomputed points, never re-bucket them), and the view/axis/band
helpers. Instantiates TimelineRenderer with canvas/window stubs (no jsdom),
loading the real timeline-math.ts alongside. Skips without node.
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
const { genderPrefs } = require(process.cwd() + "/web/app/gender-prefs.ts");
const { prefs } = require(process.cwd() + "/web/app/prefs.ts");
const originalEffective = genderPrefs.effective;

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

// _updateView: Phrase follows the playhead; Full spans the whole recording.
tr.duration = 120;
tr.cursorTime = 60;
tr.zoomMode = 'phrase';
tr._updateView();
assert.strictEqual(tr.viewEnd - tr.viewStart, tr.PHRASE_SECONDS, 'phrase window width');
assert.ok(tr.viewStart < 60 && tr.viewEnd > 60, 'phrase window contains the cursor');
// Phrase window clamps at the start and end of the recording (runs every
// frame during playback, so the clamp is load-bearing).
tr.cursorTime = 0;
tr._updateView();
assert.strictEqual(tr.viewStart, 0, 'clamp at start: no negative viewStart');
assert.strictEqual(tr.viewEnd, tr.PHRASE_SECONDS, 'clamp at start: full window');
tr.cursorTime = 120;
tr._updateView();
assert.strictEqual(tr.viewEnd, 120, 'clamp at end: no overscroll past duration');
assert.strictEqual(tr.viewStart, 120 - tr.PHRASE_SECONDS, 'clamp at end: full window');
tr.zoomMode = 'full';
tr._updateView();
assert.strictEqual(tr.viewStart, 0);
assert.strictEqual(tr.viewEnd, 120, 'full spans the recording');
// Short recordings ignore phrase windowing.
tr.duration = 5;
tr.zoomMode = 'phrase';
tr._updateView();
assert.strictEqual(tr.viewEnd, 5, 'short recording shows in full even in phrase mode');

// layoutAxisLabels: first (priority) label wins, later colliding labels hide
// (UX review V1 — the 165/155 stack). Gridlines are unaffected; only `show`
// drives label drawing.
const layout = TimelineRenderer.layoutAxisLabels;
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

// _laneBand: the user's resolved target band wins (Settings overrides and
// non-feminine profiles must move the shading); the feminine reference band
// is only the fallback for payloads that predate `targets`.
const ranges = { feminine: { low: 165, high: 255 }, masculine: { low: 90 } };
assert.deepStrictEqual(
  tr._laneBand(ranges, { low: 145, high: 175 }),
  { low: 145, high: 175, name: 'target' }
);
assert.deepStrictEqual(
  tr._laneBand(ranges, null),
  null
);
assert.deepStrictEqual(
  tr._laneBand(ranges, { low: 145, high: null }),
  null,
  'incomplete target has no shading'
);
assert.strictEqual(tr._laneBand(null, null), null, 'nothing to shade');

// setData threads targets through (the real math module is loaded).
tr._resize = function () {};
tr.render = function () {};
tr.setData(
  { duration: 10, pitch_contour: [], formant_tracks: [] },
  ranges,
  { pitch: { low: 145, high: 175 } }
);
assert.deepStrictEqual(tr.targets, { pitch: { low: 145, high: 175 } });
tr.setData({ duration: 10, pitch_contour: [], formant_tracks: [] }, ranges);
assert.strictEqual(tr.targets, null, 'missing targets normalize to null');

// The anti-flicker invariant: sample grids are built once per mode at load
// (sized to the plot width), and PANNING NEVER CHANGES THEM — a cursor move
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
    waveform_samples: Array.from({ length: 6000 }, (_, i) => Math.sin(i / 7)),
    waveform_sample_rate: 100,
  },
  ranges
);
assert.ok(tr2.sampled && tr2.sampled.phrase && tr2.sampled.full, 'per-mode grids at load');
const buckets = Math.max(2, Math.floor((400 - tr2.plotX0) / 3.5));
assert.ok(
  Math.abs(tr2.sampled.phrase.pitch.step - tr2.PHRASE_SECONDS / buckets) < 1e-12,
  'phrase grid step comes from the phrase span, not the current view'
);
assert.ok(Math.abs(tr2.sampled.full.pitch.step - 60 / buckets) < 1e-12, 'full grid spans the file');
assert.ok(tr2.sampled.phrase.wave.mins.length > 0, 'waveform envelope built');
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

// The resonance lane paints: its contour rides the dispersion range's scale and
// its axis reads as neutral round numbers, because the reference bands set the
// scale only and never judge this estimator (#520). Render into a recording
// context (gender coding resolves ON here — no resolver is installed) and read
// back what landed in the lane.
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
    // (F3 - F1) / 2 = 1000 Hz throughout, so every contour vertex shares one y.
    formant_tracks: Array.from({ length: 240 }, (_, i) => [i / 20, 400, 1400, 2400]),
  },
  { pitch: { masculine: { low: 90 }, androgynous: { low: 155 }, feminine: { low: 165, high: 255 } },
    formant_dispersion: dispRange }
);
const disp = trDisp.tracks.disp;
const pad = (dispRange.feminine.high - dispRange.masculine.low) * 0.08;
const scaleLo = dispRange.masculine.low - pad, scaleHi = dispRange.feminine.high + pad;
const dispY = disp.y + disp.h - ((1000 - scaleLo) / (scaleHi - scaleLo)) * disp.h;
const contourYs = drawn.filter(([n]) => n === 'quadraticCurveTo').map(([, a]) => a[3]);
assert.ok(
  contourYs.filter((y) => Math.abs(y - dispY) < 1e-9).length > 1,
  'the resonance lane strokes its contour on the dispersion range scale'
);
const dispLabels = drawn
  .filter(([n, a]) => n === 'fillText' && a[1] === trDisp.plotX0 - 4
    && a[2] >= disp.y && a[2] <= disp.y + disp.h)
  .map(([, a]) => Number(a[0]));
assert.deepStrictEqual(
  dispLabels.sort((a, b) => a - b),
  [800, 900, 1000, 1100, 1200, 1300],
  'the resonance axis is labelled with round numbers, not the band edges'
);
assert.strictEqual(
  drawn.filter(([n, a]) => n === 'fillRect' && a[1] >= disp.y && a[1] < disp.y + disp.h).length,
  0,
  'the resonance lane shades no band'
);

// With Settings' resonance unit at cm the resonance lane is drawn in
// vocal-tract length (#757): a flip repaints the loaded take with a cm axis,
// a cm lane label and the contour at 17500 / 1000 Hz = 17.5 cm. The renderer's
// preferences subscription is captured by constructing it while the store's
// subscribe is replaced.
let prefsCb = null;
const originalPrefsSubscribe = prefs.subscribe;
const originalPrefsGet = prefs.get;
prefs.subscribe = (fn) => { prefsCb = fn; };
const trCm = new TimelineRenderer({
  getContext: () => recordingCtx,
  getBoundingClientRect: () => ({ width: 400, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
});
prefs.subscribe = originalPrefsSubscribe;
trCm.setData(
  {
    duration: 12,
    pitch_contour: Array.from({ length: 240 }, (_, i) => [i / 20, 180]),
    formant_tracks: Array.from({ length: 240 }, (_, i) => [i / 20, 400, 1400, 2400]),
  },
  { pitch: { masculine: { low: 90 }, androgynous: { low: 155 }, feminine: { low: 165, high: 255 } },
    formant_dispersion: dispRange }
);
function resonanceLane() {
  const labels = drawn
    .filter(([n, a]) => n === 'fillText' && a[1] === trCm.plotX0 - 4
      && a[2] >= disp.y && a[2] <= disp.y + disp.h)
    .map(([, a]) => Number(a[0]))
    .sort((a, b) => a - b);
  const title = drawn
    .filter(([n, a]) => n === 'fillText' && a[1] === 4 && a[2] === disp.y - 12)
    .map(([, a]) => a[0]);
  return { labels, title };
}
drawn.length = 0;
trCm.render();
assert.deepStrictEqual(resonanceLane().title, [trCm.tracks.disp.label], 'Hz label by default');
drawn.length = 0;
prefs.get = () => ({ display: { resonance_unit: 'vtl_cm' } });
prefsCb();
const cmLane = resonanceLane();
assert.deepStrictEqual(cmLane.title, ['RESONANCE · vocal tract length (cm)'], 'cm lane label');
assert.deepStrictEqual(cmLane.labels, [14, 16, 18, 20, 22], 'the resonance axis reads in cm');
// Scale: the cm reference range (13.5..21.9 cm) padded 8% each side.
const cmLo = 13.5 - 8.4 * 0.08, cmHi = 21.9 + 8.4 * 0.08;
const cmY = disp.y + disp.h - ((17.5 - cmLo) / (cmHi - cmLo)) * disp.h;
assert.ok(
  drawn.filter(([n, a]) => n === 'quadraticCurveTo' && Math.abs(a[3] - cmY) < 1e-9).length > 1,
  'the resonance contour is plotted at its vocal-tract length'
);
prefs.get = originalPrefsGet;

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
    // (F3 - F1) / 2 = 600 Hz, then 1100 Hz.
    formant_tracks: Array.from({ length: 88 }, (_, i) => [i / 20, 400, 1400, i < 44 ? 1600 : 2600]),
  },
  { pitch: { masculine: { low: 90 }, androgynous: { low: 155 }, feminine: { low: 165, high: 255 } },
    formant_dispersion: dispRange }
);
// Contour vertices by stroke colour (the pitch and resonance colours differ).
const TLc = TimelineRenderer.TL;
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
    { pitch: dispRange, formant_dispersion: dispRange }
  );
  let align = 'start';
  const labels = [];
  for (const [name, args] of calls) {
    if (name === '=textAlign') align = args[0];
    if (name === 'fillText' && args[2] === r.totalHeight - 1) {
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

// _codingOn: the axis follows the shared gender-coding resolver. Unknown
// (resolver absent or /config unanswered) stays ON so the reference-edge ticks
// hold; an explicit off flips to neutral round-number ticks (#351).
assert.strictEqual(tr._codingOn(), true, 'no resolver -> on (legacy)');
genderPrefs.effective = () => false;
assert.strictEqual(tr._codingOn(), false, 'resolver off -> off');
genderPrefs.effective = () => null;
assert.strictEqual(tr._codingOn(), true, 'resolver unknown -> on');
genderPrefs.effective = () => true;
assert.strictEqual(tr._codingOn(), true, 'resolver on -> on');
genderPrefs.effective = originalEffective;

// hexToRgba: hex tokens (short + long) convert; anything else returns null so
// refreshPalette keeps the fallback instead of feeding canvas a bad colour.
const hexToRgba = TimelineRenderer.hexToRgba;
assert.strictEqual(hexToRgba('#3FD8A4', 0.4), 'rgba(63,216,164,0.4)');
assert.strictEqual(hexToRgba(' #fff ', 1), 'rgba(255,255,255,1)');
assert.strictEqual(hexToRgba('color-mix(in srgb, red, blue)', 1), null);
assert.strictEqual(hexToRgba('', 1), null);
assert.strictEqual(hexToRgba(null, 1), null);

// parseRgb: getComputedStyle normalizes any colour to rgb()/rgba(); this parses
// that back to components (comma or space/slash form). Non-rgb strings -> null.
const parseRgb = TimelineRenderer.parseRgb;
assert.deepStrictEqual(parseRgb('rgb(63, 216, 164)'), { r: 63, g: 216, b: 164, a: 1 });
assert.deepStrictEqual(parseRgb('rgba(10, 20, 30, 0.5)'), { r: 10, g: 20, b: 30, a: 0.5 });
assert.deepStrictEqual(
  parseRgb('rgb(63 216 164 / 0.4)'), { r: 63, g: 216, b: 164, a: 0.4 }, 'space/slash form'
);
assert.strictEqual(parseRgb('#3fd8a4'), null, 'hex is not an rgb() string');
assert.strictEqual(parseRgb('oklch(0.7 0.1 200)'), null, 'unnormalized -> null');
assert.strictEqual(parseRgb(''), null);

// resolveTokenRgba: hex fast path composes the alpha; empty is null; a non-hex
// token with no DOM to normalize against is null (the getComputedStyle wiring
// only runs in a browser — here document is still undefined).
const resolveTokenRgba = TimelineRenderer.resolveTokenRgba;
assert.strictEqual(resolveTokenRgba('#3FD8A4', 0.4), 'rgba(63,216,164,0.4)', 'hex fast path');
assert.strictEqual(resolveTokenRgba('', 0.4), null, 'empty -> null');
assert.strictEqual(resolveTokenRgba('oklch(0.7 0.1 200)', 0.4), null, 'no DOM -> null');

// refreshPalette: resolves solid entries from the live tokens; a derived
// translucent entry whose token is unreadable keeps its dark fallback.
const TL = TimelineRenderer.TL;
const fallbackBand = TL.band;
global.document = { documentElement: {} };
global.window.getComputedStyle = () => ({
  getPropertyValue: (name) => ({ '--ink': '#f4f1ea', '--azure': '#3c73bd' }[name] || ''),
});
TimelineRenderer.refreshPalette();
assert.strictEqual(TL.bg, '#f4f1ea', 'solid token resolved from the theme');
assert.strictEqual(TL.wave, 'rgba(60,115,189,0.3)', 'derived token resolved with alpha');
assert.strictEqual(TL.band, fallbackBand, 'missing token keeps the fallback');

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

// A gender-coding flip repaints the canvas WITHOUT re-analyzing (#351): the
// renderer subscribes to gender-prefs.ts at construction and calls render() on
// notify (render() is cheap — no re-bucket). Capture that subscriber by
// replacing genderPrefs.subscribe, then fire it.
let genderCb = null;
const prevWindowG = global.window;
global.window = {
  devicePixelRatio: 1,
  TimelineRenderer: prevWindowG.TimelineRenderer,
  addEventListener: noop,

};
const originalSubscribe = genderPrefs.subscribe;
genderPrefs.subscribe = (fn) => { genderCb = fn; };
const trGender = new TimelineRenderer({
  getContext: () => ctxStub,
  getBoundingClientRect: () => ({ width: 0, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
});
global.window = prevWindowG;
genderPrefs.subscribe = originalSubscribe;
assert.strictEqual(typeof genderCb, 'function', 'renderer subscribes to gender-coding changes');
let genderRenders = 0;
trGender.render = () => { genderRenders += 1; };
trGender.data = null;
genderCb();
assert.strictEqual(genderRenders, 0, 'a gender flip before any take loads does not paint');
trGender.data = { duration: 1 };
genderCb();
assert.strictEqual(genderRenders, 1, 'a gender-coding flip repaints the loaded take');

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


def test_timeline_palette_tokens_exist_in_both_themes() -> None:
    """refreshPalette hardcodes design-token names; a rename that drops a token
    from a theme would silently leave a mixed-theme canvas (the fallback path
    keeps the dark value). Every referenced token must still exist in BOTH theme
    blocks.

    The format is no longer constrained to plain hex: refreshPalette now
    normalizes any CSS colour (oklch(), color-mix(), named) via getComputedStyle
    (#352), so a token may legitimately move off hex. This guard is deliberately
    kept — the valuable drift check is "the token exists in both themes", not
    "it is hex" — and warns loudly (console.warn) at runtime if a token still
    fails to resolve."""
    import re

    timeline = TIMELINE_JS.read_text()
    tokens_css = (Path("src/vocal_analyzer/web/static") / "tokens.css").read_text()

    refresh = timeline[
        timeline.index("function refreshPalette") : timeline.index("// Pure axis-label layout")
    ]
    names = set(re.findall(r'"(--[a-z0-9-]+)"', refresh))
    assert names, "refreshPalette no longer names any tokens — update this test"

    # Split on the light selector LINE (the header comment also mentions it).
    dark_block, light_block = tokens_css.split('\n[data-theme="light"] {')
    for name in sorted(names):
        for block, label in ((dark_block, "dark"), (light_block, "light")):
            declarations = re.findall(re.escape(name) + r":\s*([^;]+);", block)
            assert declarations and declarations[0].strip(), (
                f"{name} (used by timeline.ts refreshPalette) is missing from the "
                f"{label} theme tokens"
            )
