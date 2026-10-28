"""Node-driven unit tests for phrase-consistency-logic.ts (phrase-consistency math).

Pins the pure logic behind the Studio phrase chips: splitting a pitch contour
into phrases at long unvoiced gaps, the per-phrase share of voiced time inside
the target band, and the furthest-excursion dip (with the word spoken there).
Covers sparse / unvoiced-heavy contours and the no-band / no-transcript
degrade paths. Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

PHRASE_LOGIC_JS = Path("web/app/studio/phrase-consistency-logic.ts")

HARNESS = r"""
const fs = require('fs');
require(require.resolve('tsx/cjs', { paths: [process.cwd()] }));
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const chartModule = require(require("path").resolve(p));
const P = chartModule;

// ── estimateHop: median positive frame hop ───────────────────────────────────
assert.strictEqual(P.estimateHop([[0, 1], [0.01, 1], [0.02, 1]]), 0.01);
assert.strictEqual(P.estimateHop([]), 0.01, 'empty -> safe default');

// ── splitPhrases: a long unvoiced gap breaks a phrase ────────────────────────
var contour = [[0.0, 150], [0.5, 150], [1.0, 150], [2.5, 150], [3.0, 150]];
var phrases = P.splitPhrases(contour, 1.0);
assert.strictEqual(phrases.length, 2, 'a >1s gap between voiced frames splits');
assert.deepStrictEqual([phrases[0].start, phrases[0].end], [0.0, 1.0]);
assert.deepStrictEqual([phrases[1].start, phrases[1].end], [2.5, 3.0]);
assert.strictEqual(phrases[0].frames.length, 3);
// Nulls widen the gap but never become phrase frames.
var withNulls = [[0.0, 150], [0.02, null], [2.0, 150]];
var split2 = P.splitPhrases(withNulls, 1.0);
assert.strictEqual(split2.length, 2, 'unvoiced stretch >1s between voiced frames splits');
assert.ok(split2.every(function (ph) { return ph.frames.length === 1; }), 'one voiced frame each');
// A short gap keeps one phrase.
assert.strictEqual(P.splitPhrases([[0.0, 150], [0.5, 150]], 1.0).length, 1);

// ── phraseConsistency: in-band share + furthest dip + word naming ────────────
var band = { low: 165, high: 255 };
// One phrase, hop 0.01: two frames in band (200), two below (150, 140).
var mixed = [[0.00, 200], [0.01, 200], [0.02, 150], [0.03, 140]];
var words = [{ text: 'going', start: 0.02, end: 0.05 }];
var reads = P.phraseConsistency(mixed, band, words, 1.0);
assert.strictEqual(reads.length, 1);
var r0 = reads[0];
assert.ok(Math.abs(r0.pctInBand - 0.5) < 1e-9, 'half the voiced time in band');
assert.ok(Math.abs(r0.voicedSeconds - 0.04) < 1e-9);
assert.ok(Math.abs(r0.inBandSeconds - 0.02) < 1e-9);
assert.ok(r0.dip, 'a dip is reported');
assert.strictEqual(r0.dip.side, 'under', 'drifted under the band');
assert.ok(Math.abs(r0.dip.time - 0.03) < 1e-9, 'dip is the furthest frame (140, not 150)');
assert.strictEqual(r0.dip.word, 'going', 'names the word spoken at the dip');

// All-in-band phrase: no dip, full pct.
var allIn = P.phraseConsistency([[0, 200], [0.01, 210]], band, words, 1.0);
assert.strictEqual(allIn[0].dip, null, 'no dip when the phrase stays in band');
assert.strictEqual(allIn[0].pctInBand, 1);

// An excursion over the band is reported as 'over'.
var high = P.phraseConsistency([[0, 300]], band, [], 1.0);
assert.strictEqual(high[0].dip.side, 'over');

// Equal-magnitude excursions: the EARLIEST frame keeps the dip (strict '>'),
// so the reported word is stable rather than drifting to a later repeat.
var tieWords = [
  { text: 'first', start: 0.0, end: 0.015 },
  { text: 'second', start: 0.015, end: 0.04 },
];
var tie = P.phraseConsistency([[0.00, 150], [0.02, 150]], band, tieWords, 1.0);
assert.ok(Math.abs(tie[0].dip.time - 0.0) < 1e-9, 'earliest equal excursion wins');
assert.strictEqual(tie[0].dip.word, 'first');

// The quoted word drops the punctuation Whisper attaches; a word that is only
// punctuation names no word, so the note gives the time.
var spoken = [
  { text: 'today?', start: 0.0, end: 0.1 },
  { text: '"still."', start: 0.2, end: 0.3 },
  { text: "I'm", start: 0.4, end: 0.5 },
  { text: '?', start: 0.6, end: 0.7 },
];
assert.strictEqual(P.wordAt(0.05, spoken), 'today');
assert.strictEqual(P.wordAt(0.25, spoken), 'still');
assert.strictEqual(P.wordAt(0.45, spoken), "I'm");
assert.strictEqual(P.wordAt(0.65, spoken), null);

// Degrade: no words -> dip.word is null but the read still stands.
var noWords = P.phraseConsistency(mixed, band, [], 1.0);
assert.strictEqual(noWords[0].dip.word, null, 'no transcript -> no word name');
assert.ok(Math.abs(noWords[0].pctInBand - 0.5) < 1e-9, 'the read is unaffected by missing words');

// No band -> nothing to judge against.
assert.deepStrictEqual(P.phraseConsistency(mixed, null, words, 1.0), []);
assert.deepStrictEqual(P.phraseConsistency(mixed, { low: null, high: 255 }, words, 1.0), []);
// Empty contour -> no phrases.
assert.deepStrictEqual(P.phraseConsistency([], band, words, 1.0), []);

console.log('OK');
"""


@pytest.mark.requires_node
def test_phrase_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(PHRASE_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
