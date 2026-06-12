"""Node-driven unit tests for the timeline's pure logic.

Covers the load-bearing new pieces the DOM golden boots but doesn't assert: the
per-frame formant-dispersion derivation and the downsample-to-buckets used to
keep long recordings cheap. Instantiates TimelineRenderer with canvas/window
stubs (no jsdom). Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

TIMELINE_JS = Path("src/vocal_analyzer/web/static/timeline.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);

global.window = { devicePixelRatio: 1, addEventListener: function () {} };
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const TimelineRenderer = global.window.TimelineRenderer;

function noop() {}
const ctxStub = new Proxy({}, { get: () => noop });
const canvas = {
  getContext: () => ctxStub,
  getBoundingClientRect: () => ({ width: 0, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
};
const tr = new TimelineRenderer(canvas);

// _computeDispersion: (F3-F1)/2 when F3 present, else (F2-F1), else null.
const disp = tr._computeDispersion([
  [0.0, 400, 1500, 2400], // (2400-400)/2 = 1000
  [0.1, 400, 1500, null], // 1500-400 = 1100
  [0.2, null, 1500, 2400], // f1 missing -> null
  [0.3, null, null, null], // null
]);
assert.deepStrictEqual(disp, [[0.0, 1000], [0.1, 1100], [0.2, null], [0.3, null]]);

// _downsample: median per bucket within [viewStart, viewEnd]; empty -> null.
tr.viewStart = 0;
tr.viewEnd = 4;
// bucket 0: median(10,20,30)=20; bucket 3: 100
const series = [[0.5, 10], [0.6, 30], [0.7, 20], [3.5, 100]];
const out = tr._downsample(series, 4);
assert.strictEqual(out.length, 4, 'one entry per bucket');
assert.strictEqual(out[0].v, 20, 'bucket 0 median');
assert.strictEqual(out[1], null, 'empty bucket -> null');
assert.strictEqual(out[2], null, 'empty bucket -> null');
assert.strictEqual(out[3].v, 100, 'bucket 3 median');

// _downsample with a zero-width view must not throw (all-null buckets).
tr.viewStart = 2;
tr.viewEnd = 2;
const zero = tr._downsample([[2, 5]], 3);
assert.deepStrictEqual(zero, [null, null, null], 'zero-width span -> all null');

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
  { low: 165, high: 255, name: 'feminine' }
);
assert.deepStrictEqual(
  tr._laneBand(ranges, { low: 145, high: null }),
  { low: 165, high: 255, name: 'feminine' },
  'half-open target band falls back'
);
assert.strictEqual(tr._laneBand(null, null), null, 'nothing to shade');

// setData threads targets through (smoothing path needs the math module)
global.window.vaTimelineMath = {
  movingMedian: (s) => s || [],
  bridgeGaps: (s) => s || [],
};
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

// hexToRgba: hex tokens (short + long) convert; anything else returns null so
// refreshPalette keeps the fallback instead of feeding canvas a bad colour.
const hexToRgba = TimelineRenderer.hexToRgba;
assert.strictEqual(hexToRgba('#3FD8A4', 0.4), 'rgba(63,216,164,0.4)');
assert.strictEqual(hexToRgba(' #fff ', 1), 'rgba(255,255,255,1)');
assert.strictEqual(hexToRgba('color-mix(in srgb, red, blue)', 1), null);
assert.strictEqual(hexToRgba('', 1), null);
assert.strictEqual(hexToRgba(null, 1), null);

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

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_timeline_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(TIMELINE_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout


def test_timeline_palette_tokens_exist_in_both_themes() -> None:
    """refreshPalette hardcodes design-token names; a rename or a move to a
    non-hex format (oklch/color-mix) in tokens.css would silently leave a
    mixed-theme canvas, because the fallback path keeps the dark value with
    no console output. Every referenced token must exist in BOTH theme
    blocks as plain hex — the only format hexToRgba understands."""
    import re

    static_dir = TIMELINE_JS.parent
    timeline = TIMELINE_JS.read_text()
    tokens_css = (static_dir / "tokens.css").read_text()

    refresh = timeline[
        timeline.index("function refreshPalette") : timeline.index("// Pure axis-label layout")
    ]
    names = set(re.findall(r'"(--[a-z0-9-]+)"', refresh))
    assert names, "refreshPalette no longer names any tokens — update this test"

    # Split on the light selector LINE (the header comment also mentions it).
    dark_block, light_block = tokens_css.split('\n[data-theme="light"] {')
    for name in sorted(names):
        for block, label in ((dark_block, "dark"), (light_block, "light")):
            declarations = re.findall(
                re.escape(name) + r":\s*(#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?)\s*;", block
            )
            assert declarations, (
                f"{name} (used by timeline.js refreshPalette) is missing from the "
                f"{label} theme tokens or is no longer plain hex"
            )
