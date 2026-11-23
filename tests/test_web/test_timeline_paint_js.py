"""What the Studio timeline paints: the words lane, the playhead, the band strip and the readout.

Drives TimelineRenderer against a recording canvas context (no jsdom) and reads
the colors and widths each mark was drawn with. With no stylesheet the palette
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
const { TL } = require(process.cwd() + "/web/app/studio/timeline-palette.ts");

function noop() {}
const measureText = (text) => ({ width: String(text).length * 6 });
const painted = [];
const paintCtx = new Proxy({}, {
  get: (_t, name) => (name === 'measureText'
    ? measureText
    : (...args) => { painted.push([name, args]); }),
  set: (_t, name, value) => { painted.push(['=' + name, [value]]); return true; },
});
function renderer(width) {
  return new TimelineRenderer({
    getContext: () => paintCtx,
    getBoundingClientRect: () => ({ width, height: 0, left: 0, top: 0 }),
    addEventListener: noop,
    style: {},
  });
}
const pitchRange = {
  masculine: { low: 90 }, androgynous: { low: 155 }, feminine: { low: 165, high: 255 },
};
const word = (text, start, end, outside) => ({ text, start, end, outside });
// Each paint as (name, args) with the fill, stroke and width current at that point.
function marks() {
  let fill = null, stroke = null, width = null, align = null;
  const out = [];
  for (const [name, args] of painted) {
    if (name === '=fillStyle') fill = args[0];
    else if (name === '=strokeStyle') stroke = args[0];
    else if (name === '=lineWidth') width = args[0];
    else if (name === '=textAlign') align = args[0];
    else out.push({ name, args, fill, stroke, width, align });
  }
  return out;
}

// A 4 s take on an 800 px canvas: 200 px per second, so the words lane shows the words. The
// playhead at 1.5 s sits in "harbour" (1.2-1.9 s): that word gets a --surface-2 box and --text-1
// text; "the", mostly outside the band, is in --status-out-ink. The playhead is a 2 px --text-1
// line from the top of the pitch lane to the bottom of the words lane. The pitch lane shades the
// band in --band-lane and writes its edges at the right edge.
const trWords = renderer(800);
const views = [];
trWords.onView((state) => views.push(state));
trWords.setData(
  {
    duration: 4,
    pitch_contour: Array.from({ length: 80 }, (_, i) => [i / 20, 200]),
    formant_tracks: [],
    word_segments: [],
  },
  null,
  { pitch: pitchRange },
  { pitch: { low: 165, high: 255 } },
);
trWords.setRows([{ kind: 'phrase', start: 0.5, end: 1.9, inBand: 0.5,
  words: [word('the', 0.5, 1.0, true), word('harbour', 1.2, 1.9, false)] }]);
painted.length = 0;
trWords.setCursorTime(1.5);
const words = trWords.tracks.words, pitchLane = trWords.tracks.pitch;
const inPitchLane = (y) => y >= pitchLane.y && y < pitchLane.y + pitchLane.h;
const xOf = (t) => Math.round(trWords._timeToX(t));
const all = marks();
assert.deepStrictEqual(
  all.filter((m) => m.name === 'fillRect' && m.args[1] === words.y)
    .map((m) => [Math.round(m.args[0]), m.fill]),
  [[xOf(1.2) - 4, '#28272f']],
  'the current word alone sits on a --surface-2 box');
const textFills = Object.fromEntries(
  all.filter((m) => m.name === 'fillText').map((m) => [m.args[0], m.fill]));
assert.strictEqual(textFills.harbour, '#f1eff4', 'the current word is in --text-1');
assert.strictEqual(textFills.the, '#a7abdd', 'a word mostly outside the band: --status-out-ink');
assert.deepStrictEqual(
  all.filter((m) => m.name === 'lineTo' && m.args[1] === words.y + words.h)
    .map((m) => [m.stroke, m.width, m.args[0]]),
  [['#f1eff4', 2, trWords._timeToX(1.5)]],
  'the playhead is a 2 px --text-1 line down to the words lane');
const bandFill = 'rgba(255,255,255,0.09)';
assert.ok(all.some((m) => m.name === 'fillRect' && inPitchLane(m.args[1]) && m.fill === bandFill),
  'the pitch lane shades the band in --band-lane');
assert.deepStrictEqual(
  all.filter((m) => m.name === 'fillText' && m.args[1] === 796)
    .map((m) => [m.args[0], m.align, m.fill]),
  [['255 Hz', 'right', '#948f9c'], ['165 Hz', 'right', '#948f9c']],
  'the band edges are written right-aligned at the right edge in --text-3');
assert.strictEqual(all.filter((m) => m.name === 'fillText' && m.args[0] === 'Pitch')[0].fill,
  TL.pitch, 'the lane label takes the pitch hue');
assert.deepStrictEqual(views[views.length - 1],
  { zoom: 'full', view: { start: 0, end: 4 }, caption: 'Whole recording, 0:04' },
  'a take shorter than the Phrase span shows whole');

// The pointer over the lanes: the readout at that time, and nothing once it leaves.
const hovers = [];
trWords.onHover((h) => hovers.push(h));
trWords._setHover(trWords._timeToX(1.5));
assert.deepStrictEqual(hovers[0].readout,
  { time: '0:01.5', word: 'harbour', resonance: null,
    pitch: { text: '200 Hz', status: 'inside your band', state: 'in' } });
assert.strictEqual(hovers[0].x, trWords._timeToX(1.5));
trWords._setHover(null);
assert.strictEqual(hovers[1], null, 'leaving clears the readout');

// The edge numbers "255 Hz" and "165 Hz" (36 px here) stand in a 36 + 8 = 44 px column at the
// right edge, so time runs across 800 - 44 = 756 px. The pointer at x 200 draws a 1 px --text-2
// line on the pixel grid down to the words lane, beside the playhead at 1.5 s (1.5 / 4 x 756 =
// 283.5); leaving repaints without it.
const lines = () => marks().filter((m) => m.name === 'lineTo' && m.args[1] === words.y + words.h)
  .map((m) => [m.stroke, m.width, m.args[0]]);
painted.length = 0;
trWords._setHover(200);
assert.deepStrictEqual(lines(), [['#b4b1bc', 1, 200.5], ['#f1eff4', 2, 283.5]],
  'a hairline at the pointer, then the playhead');
painted.length = 0;
trWords._setHover(null);
assert.deepStrictEqual(lines(), [['#f1eff4', 2, 283.5]],
  'the pointer line goes with the pointer');

// The pitch contour is clipped to the 756 px plot, and the edge numbers' patches start right of
// it, 796 - 36 - 1 = 759 px: no stretch of the contour runs under a number.
painted.length = 0;
trWords.setCursorTime(1);
const clips = marks().filter((m) => m.name === 'rect' && m.args[1] === pitchLane.y)
  .map((m) => m.args[2]);
assert.deepStrictEqual(clips, [756], 'the contour stops at the plot\'s right edge');
const numberPatches = marks().filter((m) => !m.name.startsWith('='))
  .filter((m, i, all) => m.name === 'fillRect'
  && all[i + 1] && all[i + 1].name === 'fillText' && /Hz$/.test(all[i + 1].args[0]))
  .map((m) => m.args[0]);
assert.deepStrictEqual(numberPatches, [759, 759], 'the edge numbers sit right of the contour');

// The playhead at 0:00 crosses the lane names ("Pitch" is 5 x 6 = 30 px wide here): each name is
// drawn once, after the playhead, on a --surface-0 patch 1 px wider than the text each side.
const labelPaints = (name) => marks()
  .filter((m) => m.name === 'fillText' && m.args[0] === name).length;
painted.length = 0;
trWords.setCursorTime(0);
assert.deepStrictEqual(
  marks().filter((m) => m.name === 'fillRect' && m.args[0] === 0 && m.args[1] === pitchLane.y - 1)
    .map((m) => [m.fill, m.args[2], m.args[3]]),
  [['#141319', 32, 16]], 'a --surface-0 patch under the pitch lane name');
assert.deepStrictEqual(['Pitch', 'Resonance (F1\u2013F3)', 'Words'].map(labelPaints), [1, 1, 1]);

// The docked phone timeline (56 and 48 px lanes, 12 px apart, named inside their top-left) on a
// 390 px canvas, the voice at 300 Hz and the playhead at 2 s (x 195, clear of the names). With the
// 165-255 Hz band the axis runs 75-345 Hz, so 300 Hz sits at y = 56 - 225/270 x 56 = 9.3, through
// "Pitch" (y 0 to 13). The contour is stroked first; the name follows straight after its
// --surface-0 patch at (0, -1), 32 x 16. The band's high edge, 255 Hz, sits at y 18.7, on the
// pixel grid 19.5; its number "255 Hz" (36 px) is drawn bottom-aligned at (386, 16.5) on a patch
// from x 386 - 36 - 1 = 349 to the canvas's edge (41 px) and from y 16.5 - 15 = 1.5, also after
// the contour.
const trPhone = renderer(390);
trPhone.setLayout({ pitch: 56, resonance: 48, gap: 12, compact: true });
trPhone.setData(
  { duration: 4, pitch_contour: Array.from({ length: 80 }, (_, i) => [i / 20, 300]),
    formant_tracks: [], word_segments: [] },
  null,
  { pitch: pitchRange },
  { pitch: { low: 165, high: 255 } },
);
painted.length = 0;
trPhone.setCursorTime(2);
const phone = marks();
const contour = phone.findIndex((m) => m.name === 'stroke' && m.stroke === TL.pitch);
const textAt = (text) => phone.findIndex((m) => m.name === 'fillText' && m.args[0] === text);
assert.ok(contour >= 0, 'the pitch contour is stroked');
for (const [text, patch] of [['Pitch', [0, -1, 32, 16]], ['255 Hz', [349, 1.5, 41, 16]]]) {
  const at = textAt(text);
  assert.ok(at > contour, `${text} is drawn after the contour`);
  const before = phone.slice(0, at).filter((m) => !m.name.startsWith('=')).at(-1);
  assert.deepStrictEqual([before.name, before.fill, ...before.args],
    ['fillRect', '#141319', ...patch],
    `${text} sits on a --surface-0 patch`);
}

// New rows (the person stored "harbor" in place of "harbour") repaint the words lane at once.
painted.length = 0;
trWords.setRows([{ kind: 'phrase', start: 0.5, end: 1.9, inBand: 0.5,
  words: [word('the', 0.5, 1.0, true), word('harbor', 1.2, 1.9, false)] }]);
const laneWords = marks()
  .filter((m) => m.name === 'fillText' && m.args[2] > words.y - 1 && m.args[2] < words.y + words.h)
  .map((m) => m.args[0]);
assert.deepStrictEqual(laneWords, ['the', 'harbor', 'Words']);

// The Cursor readout under a pointer that does not move reads the newly stored word.
const readWords = [];
trWords.onHover((hover) => readWords.push(hover && hover.readout.word));
trWords._setHover(trWords._timeToX(1.5));
trWords.setRows([{ kind: 'phrase', start: 0.5, end: 1.9, inBand: 0.5,
  words: [word('the', 0.5, 1.0, true), word('harbour.', 1.2, 1.9, false)] }]);
assert.deepStrictEqual(readWords, ['harbor', 'harbour.']);

// A word at the lane's left edge: the lane's name gives way to it. Where two words would overlap,
// the word being spoken is drawn and its neighbor left out, whichever comes first.
const laneTexts = () => marks()
  .filter((m) => m.name === 'fillText' && m.args[2] > words.y - 1 && m.args[2] < words.y + words.h)
  .map((m) => m.args[0]);
trWords.setRows([{ kind: 'phrase', start: 0.05, end: 0.9, inBand: 0.5,
  words: [word('the', 0.05, 0.1, false), word('harbour', 0.12, 0.9, false)] }]);
painted.length = 0;
trWords.setCursorTime(0.5);
assert.deepStrictEqual(laneTexts(), ['harbour'], 'the later word is spoken: the earlier gives way');
painted.length = 0;
trWords.setCursorTime(0.07);
assert.deepStrictEqual(laneTexts(), ['the'], 'the earlier word is spoken: the later gives way');

// A 60 s take at Full on 800 px: 13 px per second, so the words lane shows one block per phrase,
// its bottom part in --status-in-ink for the share inside the band; the phrase being played is
// lit; a no-words stretch is a dash labeled "No words".
const trBlocks = renderer(800);
const blockViews = [];
trBlocks.onView((state) => blockViews.push(state));
trBlocks.setData(
  { duration: 60, pitch_contour: [[0, 200]], formant_tracks: [], word_segments: [] },
  null,
  { pitch: pitchRange },
  { pitch: { low: 165, high: 255 } },
);
trBlocks.setRows([
  { kind: 'phrase', start: 2, end: 12, inBand: 0.5, words: [word('one', 2, 3, false)] },
  { kind: 'no-words', start: 14, end: 20, inBand: null, words: [] },
  { kind: 'phrase', start: 30, end: 40, inBand: null, words: [word('two', 30, 31, false)] },
]);
trBlocks.setZoomMode('full');
painted.length = 0;
trBlocks.setCursorTime(35);
const lane = trBlocks.tracks.words;
const bx = (t) => trBlocks._timeToX(t);
const inLane = (y) => y >= lane.y && y < lane.y + lane.h;
const blocks = marks().filter((m) => m.name === 'fillRect' && inLane(m.args[1]))
  .map((m) => [m.args[0], m.args[1] - lane.y, m.args[2], m.args[3], m.fill]);
assert.deepStrictEqual(blocks, [
  [bx(2), 0, bx(12) - bx(2), lane.h, '#28272f'],
  [bx(2), lane.h / 2, bx(12) - bx(2), lane.h / 2, '#8fd0ab'],
  [bx(14), lane.h / 2 - 1.5, bx(20) - bx(14), 3, '#948f9c'],
  [bx(30), 0, bx(40) - bx(30), lane.h, '#28272f'],
  [bx(30), 0, bx(40) - bx(30), lane.h, 'rgba(241,239,244,0.22)'],
], 'phrase blocks with their in-band share, the no-words dash and the lit current phrase');
const blockTexts = marks()
  .filter((m) => m.name === 'fillText' && m.args[2] > lane.y - 20 && m.args[2] < lane.y + lane.h)
  .map((m) => m.args[0]);
assert.deepStrictEqual(blockTexts, ['No words']);
assert.deepStrictEqual(blockViews[blockViews.length - 1].caption, 'Whole recording, 1:00');
trBlocks.setZoomMode('phrase');
assert.deepStrictEqual(blockViews[blockViews.length - 1],
  { zoom: 'phrase', view: { start: 29.5, end: 40.5 }, caption: 'Phrase 2, 0:30 to 0:40' },
  'at Phrase the view fits the phrase under the playhead and the caption names it');
trBlocks.setCursorTime(16);
assert.deepStrictEqual(blockViews[blockViews.length - 1],
  { zoom: 'phrase', view: { start: 13.5, end: 20.5 }, caption: 'No words, 0:14 to 0:20' },
  'in a stretch without words the view fits it and the caption names it');

// Nine words with a verdict, the playhead before them all. With 7 of 9 outside the band (more than
// two thirds) the lane draws every word in --text-2, as the rows draw none bold; with 5 of 9 the
// five outside keep --status-out-ink.
const nine = (outsideCount) => [{ kind: 'phrase', start: 0.5, end: 3.2, inBand: 0.3,
  words: ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i']
    .map((text, i) => word(text, 0.5 + i * 0.3, 0.7 + i * 0.3, i < outsideCount)) }];
const laneFills = () => marks()
  .filter((m) => m.name === 'fillText' && m.args[2] > words.y - 1 && m.args[2] < words.y + words.h
    && m.args[0] !== 'Words')
  .map((m) => m.args[0] + ' ' + m.fill);
trWords.setCursorTime(0);
painted.length = 0;
trWords.setRows(nine(7));
assert.deepStrictEqual(laneFills(), [
  'a #b4b1bc', 'b #b4b1bc', 'c #b4b1bc', 'd #b4b1bc', 'e #b4b1bc',
  'f #b4b1bc', 'g #b4b1bc', 'h #b4b1bc', 'i #b4b1bc',
],
  'most words outside the band: no word in the outside ink');
painted.length = 0;
trWords.setRows(nine(5));
assert.deepStrictEqual(laneFills(), [
  'a #a7abdd', 'b #a7abdd', 'c #a7abdd', 'd #a7abdd', 'e #a7abdd',
  'f #b4b1bc', 'g #b4b1bc', 'h #b4b1bc', 'i #b4b1bc',
], 'five of nine outside: those five keep the outside ink');

// A take with no transcript: no words lane, no "Words" name, and a canvas without the lane and
// the gap before it, 20 + 150 + 36 + 110 + 22 = 338 px at full height; rows bring the lane
// back, 402 px.
const trBare = renderer(800);
trBare.setData(
  { duration: 4, pitch_contour: [[0, 200], [1, 210]], formant_tracks: [], word_segments: [] },
  null,
  { pitch: pitchRange },
  { pitch: { low: 165, high: 255 } },
);
trBare.setRows([]);
painted.length = 0;
trBare.setCursorTime(1);
assert.strictEqual(trBare.canvas.style.height, '338px');
assert.ok(!marks().some((m) => m.name === 'fillText' && m.args[0] === 'Words'),
  'no words lane is named');
assert.deepStrictEqual(
  marks().filter((m) => m.name === 'lineTo' && m.stroke === '#f1eff4').map((m) => m.args[1]),
  [20 + 150 + 36 + 110], 'the playhead ends at the foot of the resonance lane');
trBare.setRows([{ kind: 'phrase', start: 0.5, end: 1.9, inBand: 0.5,
  words: [word('the', 0.5, 1.0, false)] }]);
assert.strictEqual(trBare.canvas.style.height, '402px');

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
