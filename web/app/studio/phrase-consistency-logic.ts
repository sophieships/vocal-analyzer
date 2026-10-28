import type { TranscriptSegment, TargetBandView } from '../application/generated';
import type { Series } from './timeline-math';
export interface Phrase { start: number; end: number; frames: Array<[number, number]> }
export interface PhraseRead { index: number; start: number; end: number; voicedSeconds: number; inBandSeconds: number; pctInBand: number; dip: {side: 'under' | 'over'; time: number; word: string | null} | null }
/*
 * Pure phrase-consistency math for Studio — extracted so the phrase splitting
 * and per-phrase target-band read are unit-testable without a DOM.
 *
 * Input is the timeline pitch contour: a time-sorted array of [seconds,
 * f0|null] pairs (null marks an unvoiced/unmeasured frame), plus the user's
 * pitch target band and (optionally) the aligned word segments. A phrase is a
 * run of voiced frames bounded by unvoiced gaps longer than `gapSeconds` — the
 * same "phrases read as one stroke" idea the timeline smoother uses, applied
 * here to score consistency rather than to draw. The read is framed as
 * information, never failure: it reports what fraction of each phrase's voiced
 * time sat inside the band, and — when a phrase drifted out — the single
 * furthest excursion and the word spoken there.
 */

export const DEFAULT_GAP_SECONDS = 1.0; // unvoiced gaps longer than this break a phrase

// Median positive frame hop across the contour — the per-frame time weight.
// Frame hops vary between recordings, so this is measured, not assumed.
export function estimateHop(contour: Series) {
  var diffs = [];
  for (var i = 1; i < contour.length; i++) {
    var dt = contour[i][0] - contour[i - 1][0];
    if (dt > 0) diffs.push(dt);
  }
  if (!diffs.length) return 0.01;
  diffs.sort(function (a, b) { return a - b; });
  return diffs[Math.floor(diffs.length / 2)] || 0.01;
}

// Split a pitch contour into phrases (runs of voiced frames). A gap between
// consecutive voiced frames longer than `gapSeconds` starts a new phrase.
// Each phrase: { start, end, frames: [[t, v], ...] } (voiced frames only).
export function splitPhrases(contour: Series | null, gapSeconds?: number | null): Phrase[] {
  var gap = gapSeconds == null ? DEFAULT_GAP_SECONDS : gapSeconds;
  var phrases: Phrase[] = [];
  var current: Phrase | null = null;
  var lastVoicedT: number | null = null;
  (contour || []).forEach(function (frame) {
    var t = frame[0];
    var v = frame[1];
    if (v == null) return; // unvoiced frames only widen the gap
    if (current && lastVoicedT != null && t - lastVoicedT > gap) {
      phrases.push(current);
      current = null;
    }
    if (!current) current = { start: t, end: t, frames: [] };
    current.frames.push([t, v]);
    current.end = t;
    lastVoicedT = t;
  });
  if (current) phrases.push(current);
  return phrases;
}

// Signed distance of a value outside a {low, high} band: negative below,
// positive above, 0 inside.
function outsideBy(value: number, band: TargetBandView) {
  if (value < band.low) return value - band.low; // negative
  if (value > band.high) return value - band.high; // positive
  return 0;
}

// Word covering a time from the aligned word segments ({text, start, end}),
// without the punctuation Whisper attaches ("today?" reads today), or null when
// no segment covers the time or nothing but punctuation is left. First
// containing segment wins; segments need not be sorted.
export function wordAt(time: number, words?: TranscriptSegment[] | null) {
  for (var i = 0; i < (words || []).length; i++) {
    var w = words![i];
    if (w && time >= w.start && time <= w.end && w.text) {
      return String(w.text).trim().replace(/^\p{P}+|\p{P}+$/gu, "") || null;
    }
  }
  return null;
}

// Per-phrase consistency read. For each phrase:
//   { index, start, end, voicedSeconds, inBandSeconds, pctInBand (0..1),
//     dip: { side: 'under'|'over', word|null, time } | null }
// pctInBand is the share of the phrase's voiced time inside the band; dip is
// the single furthest out-of-band voiced frame (null when the whole phrase
// stayed inside the band). Returns [] when there's no band to judge against. Words
// are optional — without them dip.word is null (graceful degrade with no
// transcript), and the caller frames the chip without a name.
export function phraseConsistency(contour: Series | null, band?: TargetBandView | null, words?: TranscriptSegment[] | null, gapSeconds?: number | null): PhraseRead[] {
  if (!band || band.low == null || band.high == null) return [];
  var hop = estimateHop(contour || []);
  var phrases = splitPhrases(contour, gapSeconds);
  return phrases.map(function (phrase, index) {
    var inBand = 0;
    var total = 0;
    var worst = 0; // largest |outsideBy|
    var dip: PhraseRead["dip"] = null;
    phrase.frames.forEach(function (frame) {
      total += hop;
      var off = outsideBy(frame[1], band);
      if (off === 0) {
        inBand += hop;
      } else if (Math.abs(off) > worst) {
        worst = Math.abs(off);
        dip = { side: off < 0 ? "under" : "over", time: frame[0], word: wordAt(frame[0], words) };
      }
    });
    return {
      index: index,
      start: phrase.start,
      end: phrase.end,
      voicedSeconds: total,
      inBandSeconds: inBand,
      pctInBand: total > 0 ? inBand / total : 0,
      dip: dip,
    };
  });
}

