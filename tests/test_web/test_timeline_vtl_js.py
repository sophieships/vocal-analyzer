"""Node-driven tests for the Studio timeline's resonance lane in vocal-tract length.

With Settings' resonance unit at cm the timeline converts every dispersion
contour frame, the lane extent and the reference bands through settings-logic.ts
`vtlCm`. Instantiates TimelineRenderer with canvas/window stubs (no jsdom: the
lane is canvas drawing) and reads back the recorded draw calls. Skips without
node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

TIMELINE_JS = Path("web/app/studio/timeline.ts")
WORKER_URL_HOOKS = Path(__file__).parents[1] / "web_golden" / "worker-url.mjs"

HARNESS = r"""
const assert = require('assert');
const [p] = process.argv.slice(2);

global.window = {
  location: { origin: "http://localhost" },
  devicePixelRatio: 1, addEventListener: function () {},
};
const { TimelineRenderer } = require(require("path").resolve(p));
const { prefs } = require(process.cwd() + "/web/app/prefs.ts");

function noop() {}
// 9px monospace: about 5.4 px per character.
const measureText = (text) => ({ width: String(text).length * 5.4 });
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
const pitchRange = {
  masculine: { low: 90 }, androgynous: { low: 155 }, feminine: { low: 165, high: 255 },
};
function renderer() {
  return new TimelineRenderer({
    getContext: () => recordingCtx,
    getBoundingClientRect: () => ({ width: 400, height: 0, left: 0, top: 0 }),
    addEventListener: noop,
    style: {},
  });
}
function resonanceLane(tr) {
  const disp = tr.tracks.disp;
  const labels = drawn
    .filter(([n, a]) => n === 'fillText' && a[1] === tr.plotX0 - 4
      && a[2] >= disp.y && a[2] <= disp.y + disp.h)
    .map(([, a]) => Number(a[0]))
    .sort((a, b) => a - b);
  const title = drawn
    .filter(([n, a]) => n === 'fillText' && a[1] === 4 && a[2] === disp.y - 12)
    .map(([, a]) => a[0]);
  return { labels, title };
}

// A flip to cm repaints the loaded take with a cm axis, a cm lane label and
// the contour at 17500 / 1000 Hz = 17.5 cm (#757). The renderer's preferences
// subscription is captured by constructing it while the store's subscribe is
// replaced.
let prefsCb = null;
const originalPrefsSubscribe = prefs.subscribe;
const originalPrefsGet = prefs.get;
prefs.subscribe = (fn) => { prefsCb = fn; };
const trCm = renderer();
prefs.subscribe = originalPrefsSubscribe;
trCm.setData(
  {
    duration: 12,
    pitch_contour: Array.from({ length: 240 }, (_, i) => [i / 20, 180]),
    formant_tracks: Array.from({ length: 240 }, (_, i) => [i / 20, 400, 1400, 2400]),
  },
  { pitch: pitchRange, formant_dispersion: dispRange }
);
const disp = trCm.tracks.disp;
drawn.length = 0;
trCm.render();
assert.deepStrictEqual(resonanceLane(trCm).title, [disp.label], 'Hz label by default');
drawn.length = 0;
prefs.get = () => ({ display: { resonance_unit: 'vtl_cm' } });
prefsCb();
const cmLane = resonanceLane(trCm);
assert.deepStrictEqual(cmLane.title, ['RESONANCE · vocal tract length (cm)'], 'cm lane label');
assert.deepStrictEqual(cmLane.labels, [14, 16, 18, 20, 22], 'the resonance axis reads in cm');
// Scale: the cm reference range padded 8% each side. 17500 / 1300 = 13.4615...
// -> 13.46 cm; 17500 / 800 = 21.875, an exact tie -> 21.88 cm (half to even).
const cmLo = 13.46 - 8.42 * 0.08, cmHi = 21.88 + 8.42 * 0.08;
const cmY = disp.y + disp.h - ((17.5 - cmLo) / (cmHi - cmLo)) * disp.h;
assert.ok(
  drawn.filter(([n, a]) => n === 'quadraticCurveTo' && Math.abs(a[3] - cmY) < 1e-9).length > 1,
  'the resonance contour is plotted at its vocal-tract length'
);

// A contour whose dispersion dips below 700 Hz still converts: (F3 - F1) / 2 =
// (1600 - 400) / 2 = 600 Hz -> 17500 / 600 = 29.17 cm, past the engine's 25 cm
// storage cap, then 1000 Hz -> 17.5 cm. The lane extent spans 13.46..29.17 cm,
// padded 8% (1.2568 cm) each side to 12.2032..30.4268 cm.
drawn.length = 0;
const trLow = renderer();
assert.doesNotThrow(() => trLow.setData(
  {
    duration: 12,
    pitch_contour: Array.from({ length: 240 }, (_, i) => [i / 20, 180]),
    formant_tracks: Array.from(
      { length: 240 }, (_, i) => [i / 20, 400, 1400, i < 120 ? 1600 : 2400]
    ),
  },
  { pitch: pitchRange, formant_dispersion: dispRange }
));
drawn.length = 0;
assert.doesNotThrow(() => trLow.render());
const lowLane = resonanceLane(trLow);
assert.deepStrictEqual(lowLane.title, ['RESONANCE · vocal tract length (cm)'], 'cm lane label');
assert.ok(lowLane.labels.some((cm) => cm > 25), `a cm label past 25 cm: ${lowLane.labels}`);
// The converted contour: every sampled frame is a number, and the two stretches
// convert to 29.17 cm (600 Hz) and 17.5 cm (1000 Hz).
const cmFrames = trLow.sampled.full.dispCm.values.filter((v) => v != null);
assert.ok(cmFrames.length > 10 && cmFrames.every(Number.isFinite), `cm frames: ${cmFrames}`);
assert.strictEqual(Math.max(...cmFrames), 29.17, '600 Hz -> 29.17 cm');
assert.strictEqual(Math.min(...cmFrames), 17.5, '1000 Hz -> 17.5 cm');
// The lane bounds: both stretches land where a 12.2032..30.4268 cm scale puts
// them. Two known values on a linear scale fix both bounds, so a lane stretched
// toward 0 cm (a null extent read as 0 by Math.min) fails here.
const lowLo = 12.2032, lowHi = 30.4268;
const lane = trLow.tracks.disp;
const yAt = (cm) => lane.y + lane.h - ((cm - lowLo) / (lowHi - lowLo)) * lane.h;
const contourY = drawn.filter(([n]) => n === 'quadraticCurveTo').map(([, a]) => a[3]);
for (const cm of [29.17, 17.5]) {
  assert.ok(
    contourY.filter((y) => Math.abs(y - yAt(cm)) < 1e-6).length > 1,
    `the contour is plotted at ${cm} cm on the 12.2032..30.4268 cm lane`
  );
}
prefs.get = originalPrefsGet;

console.log('OK');
"""


@pytest.mark.requires_node
def test_timeline_resonance_lane_in_cm(tmp_path: Path) -> None:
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
            str(TIMELINE_JS),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
