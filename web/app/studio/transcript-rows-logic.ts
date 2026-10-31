import type { TargetBandView, TranscriptSegment } from '../application/generated';
import type { AnalysisReport } from '../application/contracts';
import type { Series } from './timeline-math';

/*
 * The reading's transcript as rows (STUDIO.md, Reading item 4): one row per phrase of words,
 * and one "No words" row per voiced stretch the transcript left wordless. The words are the
 * report's, or the person's edited words when they edited the transcript; a wordless stretch
 * the person typed words into reads as their phrase. A phrase is a run of
 * words with no gap longer than PHRASE_GAP_SECONDS between one word's end and the next word's
 * start. Against the person's pitch band each phrase reads the share of its voiced frames inside
 * the band, and each word whether most of its voiced frames sat outside the band; without a
 * band, or without voiced frames, those read null and the rows carry the words alone.
 */

export interface RowWord {
  text: string;
  start: number;
  end: number;
  /** True when fewer than half of the word's voiced frames sat inside the band; null without a band or voiced frames. */
  outside: boolean | null;
  /** True for a word of the person's edit that Whisper did not write there. */
  changed: boolean;
}
/** A timed word as a transcript, Whisper's or the person's edit, carries it. */
export interface TimedWord { text: string; start: number; end: number; changed?: boolean }
export interface TranscriptRow {
  kind: 'phrase' | 'no-words';
  start: number;
  end: number;
  words: RowWord[];
  /** The share (0..1) of the row's voiced frames inside the pitch band; null without a band, voiced frames or words. */
  inBand: number | null;
}

export const PHRASE_GAP_SECONDS = 1.0;

type Report = Pick<AnalysisReport, 'transcript' | 'timeline' | 'targets'>;

/** The words a report carries: the transcript's segments, or the timeline's aligned words when it has none. */
export function reportWords(result: Report): TranscriptSegment[] {
  const own = result.transcript?.segments;
  if (own?.length) return own;
  return result.timeline?.word_segments ?? [];
}

// The first frame at or after `time` in the time-sorted contour.
function firstFrameAt(contour: Series, time: number) {
  let lo = 0;
  let hi = contour.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (contour[mid][0] < time) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

// Voiced frames between start and end: how many, and how many inside the band.
function voicedShare(contour: Series, band: TargetBandView, start: number, end: number) {
  let voiced = 0;
  let inside = 0;
  for (let i = firstFrameAt(contour, start); i < contour.length && contour[i][0] <= end; i++) {
    const value = contour[i][1];
    if (value == null) continue;
    voiced += 1;
    if (value >= band.low && value <= band.high) inside += 1;
  }
  return voiced ? inside / voiced : null;
}

function phrasesOf(segments: TimedWord[], gap: number) {
  const sorted = segments.filter(s => s && s.text && isFinite(s.start) && isFinite(s.end)).sort((a, b) => a.start - b.start);
  const phrases: TimedWord[][] = [];
  for (const segment of sorted) {
    const current = phrases[phrases.length - 1];
    if (current && segment.start - current[current.length - 1].end <= gap) current.push(segment);
    else phrases.push([segment]);
  }
  return phrases;
}

// The share of the voiced frames between start and end inside the report's pitch band.
function bandShare(result: Report) {
  const contour = result.timeline?.pitch_contour ?? [];
  const band = result.targets?.pitch ?? null;
  const judged = band && band.low != null && band.high != null && contour.length ? band : null;
  return (start: number, end: number) => (judged ? voicedShare(contour, judged, start, end) : null);
}

/** `words` as a row reads them: trimmed, each marked whether it sat mostly outside the band. */
export function rowWords(result: Report, words: TimedWord[]): RowWord[] {
  const share = bandShare(result);
  return words.map(word => {
    const own = share(word.start, word.end);
    return { text: String(word.text).trim(), start: word.start, end: word.end,
      outside: own === null ? null : own < 0.5, changed: word.changed === true };
  });
}

/** The rows of a report's transcript, or of `words` in its place, in time order. */
export function transcriptRows(result: Report, words: TimedWord[] = reportWords(result), gap = PHRASE_GAP_SECONDS): TranscriptRow[] {
  const share = bandShare(result);
  const rows: TranscriptRow[] = phrasesOf(words, gap).map(phrase => {
    const start = phrase[0].start;
    const end = phrase[phrase.length - 1].end;
    return { kind: 'phrase', start, end, inBand: share(start, end), words: rowWords(result, phrase) };
  });
  for (const span of result.transcript?.non_speech_spans ?? []) {
    if (rows.some(row => row.start < span.end && row.end > span.start)) continue;
    rows.push({ kind: 'no-words', start: span.start, end: span.end, words: [], inBand: null });
  }
  return rows.sort((a, b) => a.start - b.start);
}

/** True when the row holds a word of the person's edit that Whisper did not write there. */
export function rowEdited(row: TranscriptRow) {
  return row.words.some(word => word.changed);
}

function count(n: number, one: string, many: string) {
  return n + ' ' + (n === 1 ? one : many);
}

/** "46 phrases, plus 2 parts with no words. You edited 1. Bold words sat mostly outside your band." */
export function transcriptCaption(rows: TranscriptRow[]) {
  const phrases = rows.filter(row => row.kind === 'phrase').length;
  const silent = rows.length - phrases;
  const parts = [];
  if (phrases) parts.push(count(phrases, 'phrase', 'phrases'));
  if (silent) parts.push((phrases ? 'plus ' : '') + count(silent, 'part', 'parts') + ' with no words');
  let caption = parts.join(', ') + '.';
  const edited = rows.filter(rowEdited).length;
  if (edited) caption += ' You edited ' + edited + '.';
  if (rows.some(row => row.words.some(word => word.outside))) caption += ' Bold words sat mostly outside your band.';
  return caption;
}
