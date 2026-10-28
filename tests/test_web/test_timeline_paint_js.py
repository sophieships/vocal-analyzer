"""What the Studio timeline paints: the word lane, the playhead and the band lane.

Drives TimelineRenderer against a recording canvas context (no jsdom) and reads
the colours and widths each mark was drawn with. With no stylesheet the palette
keeps the dark theme's token values (timeline-palette.ts). Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

WORKER_URL_HOOKS = Path(__file__).parents[1] / "web_golden" / "worker-url.mjs"

HARNESS = r"""
const assert = require('assert');

global.window = {
  location: { origin: "http://localhost" },
  devicePixelRatio: 1, addEventListener: function () {},
};
const { TimelineRenderer } = require(process.cwd() + "/web/app/studio/timeline.ts");
const { genderPrefs } = require(process.cwd() + "/web/app/gender-prefs.ts");
const originalEffective = genderPrefs.effective;

function noop() {}
const measureText = (text) => ({ width: String(text).length * 6 });

// The word lane, the playhead and the band lane as painted. The playhead at
// 1.5 s sits in "harbour" (1.2-1.9 s): that word's box is the background with
// --accent-fill at 22 % over it and its text in --text-1; "the" keeps the
// --surface-2 box and --text-2 text. The playhead is a 2 px --text-1 line.
// With gender coding off the pitch lane still shades the person's band.
genderPrefs.effective = () => false;
const painted = [];
const paintCtx = new Proxy({}, {
  get: (_t, name) => (name === 'measureText'
    ? measureText
    : (...args) => { painted.push([name, args]); }),
  set: (_t, name, value) => { painted.push(['=' + name, [value]]); return true; },
});
const trWords = new TimelineRenderer({
  getContext: () => paintCtx,
  getBoundingClientRect: () => ({ width: 800, height: 0, left: 0, top: 0 }),
  addEventListener: noop,
  style: {},
});
trWords.setData(
  {
    duration: 4,
    pitch_contour: Array.from({ length: 80 }, (_, i) => [i / 20, 200]),
    formant_tracks: [],
    word_segments: [
      { text: 'the', start: 0.5, end: 1.0 },
      { text: 'harbour', start: 1.2, end: 1.9 },
    ],
  },
  {
    pitch: {
      masculine: { low: 90 },
      androgynous: { low: 155 },
      feminine: { low: 165, high: 255 },
    },
  },
  { pitch: { low: 165, high: 255 } }
);
painted.length = 0;
trWords.setCursorTime(1.5);
let fill = null;
let strokeColour = null;
let width = null;
const textFills = {};
const wordBoxes = [];
const playheadStrokes = [];
const pitchLaneFills = [];
const pitchLane = trWords.tracks.pitch;
const inPitchLane = (y) => y > pitchLane.y && y < pitchLane.y + pitchLane.h;
for (const [name, args] of painted) {
  if (name === '=fillStyle') fill = args[0];
  if (name === '=strokeStyle') strokeColour = args[0];
  if (name === '=lineWidth') width = args[0];
  if (name === 'fillText') textFills[args[0]] = fill;
  if (name === 'fillRect' && args[1] === trWords.tracks.words.y) {
    wordBoxes.push([Math.round(args[0]), fill]);
  }
  if (name === 'fillRect' && inPitchLane(args[1])) pitchLaneFills.push(fill);
  if (name === 'lineTo' && args[1] === trWords.totalHeight) {
    playheadStrokes.push([strokeColour, width]);
  }
}
const xOf = (t) => Math.round(trWords._timeToX(t));
assert.deepStrictEqual(wordBoxes, [
  [xOf(0.5), '#28272f'],
  [xOf(1.2), '#141319'],
  [xOf(1.2), 'rgba(241,239,244,0.22)'],
], 'the current word sits on --accent-fill at 22 % over the background');
assert.strictEqual(textFills.harbour, '#f1eff4', 'the current word is in --text-1');
assert.strictEqual(textFills.the, '#b4b1bc', 'other words are in --text-2');
assert.deepStrictEqual(playheadStrokes, [['#f1eff4', 2]], 'the playhead is a 2 px --text-1 line');
assert.ok(
  pitchLaneFills.includes('rgba(255,255,255,0.09)'),
  `with gender coding off the pitch lane still shades the band in --band-lane: ${pitchLaneFills}`
);
genderPrefs.effective = originalEffective;

console.log('OK');
"""


@pytest.mark.requires_node
def test_timeline_paints_words_playhead_and_band(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), str(harness)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
