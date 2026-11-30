import type { TargetBandView, TranscriptSegment } from '../application/generated';
import type { AnalysisReport } from '../application/contracts';
import type { Series } from './timeline-math';

/*
 * The reading's transcript as rows (STUDIO.md, Reading item 4): one row per phrase of words,
 * and one "No words" row per voiced stretch the transcript left wordless. The words are the
 * report's, or the person's edited words when they edited the transcript; a wordless stretch
 * the person typed words into reads as their phrase. A phrase is a sentence or a breath group:
 * it ends at a pause longer than ROW_PAUSE_SECONDS, or after a word ending in `.`, `?` or `!`
 * followed by a pause longer than SENTENCE_PAUSE_SECONDS, and one longer than ROW_MAX_SECONDS or
 * ROW_MAX_WORDS splits at its best break. Against the person's pitch band each phrase reads the share of its voiced frames inside
 * the band, and each word whether most of its voiced frames sat outside the band; without a
 * band, or without voiced frames, those read null and the rows carry the words alone. A word
 * Whisper gave with a probability under UNSURE_BELOW reads as unsure, so the person knows where
 * to look; a word the person changed, or one whose probability is unknown, does not. A word Whisper
 * wrote without a leading space (`joins_previous`) continues the word before it: the row reads
 * the two with no space between, and no row ends between them.
 */

export interface RowWord {
  text: string;
  start: number;
  end: number;
  /** True when fewer than half of the word's voiced frames sat inside the band; null without a band or voiced frames. */
  outside: boolean | null;
  /** True for a word of the person's edit that Whisper did not write there. */
  changed: boolean;
  /** True for a word Whisper gave with a probability under UNSURE_BELOW. */
  unsure: boolean;
  /** True for a word that continues the word before it, read with no space between. */
  joins_previous: boolean;
}
/** A timed word as a transcript, Whisper's or the person's edit, carries it; `probability` is Whisper's, 0..1, when known. */
export interface TimedWord {
  text: string;
  start: number;
  end: number;
  changed?: boolean;
  probability?: number | null;
  joins_previous?: boolean;
}
export interface TranscriptRow {
  kind: 'phrase' | 'no-words';
  start: number;
  end: number;
  words: RowWord[];
  /** The share (0..1) of the row's voiced frames inside the pitch band; null without a band, voiced frames or words. */
  inBand: number | null;
}

/** A row ends at a pause longer than this, between one word's end and the next word's start. */
const ROW_PAUSE_SECONDS = 0.6;
/** A row also ends after a sentence's last word followed by a pause longer than this. */
const SENTENCE_PAUSE_SECONDS = 0.2;
/** A row longer than either cap splits at its best break. */
const ROW_MAX_SECONDS = 10;
const ROW_MAX_WORDS = 25;
/** Whisper's probability under which a word reads as unsure. */
const UNSURE_BELOW = 0.5;
/** The fewest words a split leaves on each side, where the row has them. */
const MIN_SIDE_WORDS = 3;
// A word's last letter before any closing quote or bracket.
const SENTENCE_END = /[.?!]["'”’)\]]*$/;
const CLAUSE_END = /[,;:]["'”’)\]]*$/;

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

function endsRow(word: TimedWord, next: TimedWord) {
  const pause = next.start - word.end;
  return (
    pause > ROW_PAUSE_SECONDS ||
    (pause > SENTENCE_PAUSE_SECONDS && SENTENCE_END.test(word.text.trim()))
  );
}

// The break after row[i], ranked: both sides keep MIN_SIDE_WORDS, then a sentence end, then a
// clause mark, then the longer pause, then the nearer the middle.
function breakRank(row: TimedWord[], i: number) {
  const text = row[i].text.trim();
  const sides = Math.min(i + 1, row.length - i - 1) >= MIN_SIDE_WORDS ? 1 : 0;
  const mark = SENTENCE_END.test(text) ? 2 : CLAUSE_END.test(text) ? 1 : 0;
  return [sides, mark, row[i + 1].start - row[i].end, -Math.abs(row.length - 2 * (i + 1))];
}

function better(a: number[], b: number[]) {
  for (let k = 0; k < a.length; k++) if (a[k] !== b[k]) return a[k] > b[k];
  return false;
}

// A row over ROW_MAX_SECONDS or ROW_MAX_WORDS, split at its best break until each part is under both.
function split(row: TimedWord[]): TimedWord[][] {
  if (
    row.length < 2 ||
    (row.length <= ROW_MAX_WORDS && row[row.length - 1].end - row[0].start <= ROW_MAX_SECONDS)
  )
    return [row];
  let best = -1;
  for (let i = 0; i < row.length - 1; i++) {
    if (!row[i + 1].joins_previous && (best < 0 || better(breakRank(row, i), breakRank(row, best))))
      best = i;
  }
  if (best < 0) return [row];
  return [...split(row.slice(0, best + 1)), ...split(row.slice(best + 1))];
}

function phrasesOf(segments: TimedWord[]) {
  const sorted = segments
    .filter((s) => s && s.text && isFinite(s.start) && isFinite(s.end))
    .sort((a, b) => a.start - b.start);
  const phrases: TimedWord[][] = [];
  for (const segment of sorted) {
    const current = phrases[phrases.length - 1];
    if (current && (segment.joins_previous || !endsRow(current[current.length - 1], segment)))
      current.push(segment);
    else phrases.push([segment]);
  }
  return phrases.flatMap(split);
}

// The share of the voiced frames between start and end inside the report's pitch band.
function bandShare(result: Report) {
  const contour = result.timeline?.pitch_contour ?? [];
  const band = result.targets?.pitch ?? null;
  const judged = band && band.low != null && band.high != null && contour.length ? band : null;
  return (start: number, end: number) => (judged ? voicedShare(contour, judged, start, end) : null);
}

/** `words` as a row reads them: trimmed, each marked whether it sat mostly outside the band, whether Whisper was unsure of it and whether it joins the word before it. */
export function rowWords(result: Report, words: TimedWord[]): RowWord[] {
  const share = bandShare(result);
  return words.map((word) => {
    const own = share(word.start, word.end);
    const changed = word.changed === true;
    return {
      text: String(word.text).trim(),
      start: word.start,
      end: word.end,
      outside: own === null ? null : own < 0.5,
      changed,
      unsure: !changed && typeof word.probability === 'number' && word.probability < UNSURE_BELOW,
      joins_previous: word.joins_previous === true,
    };
  });
}

/** The rows of a report's transcript, or of `words` in its place, in time order. */
export function transcriptRows(
  result: Report,
  words: TimedWord[] = reportWords(result)
): TranscriptRow[] {
  const share = bandShare(result);
  const rows: TranscriptRow[] = phrasesOf(words).map((phrase) => {
    const start = phrase[0].start;
    const end = phrase[phrase.length - 1].end;
    return {
      kind: 'phrase',
      start,
      end,
      inBand: share(start, end),
      words: rowWords(result, phrase),
    };
  });
  for (const span of result.transcript?.non_speech_spans ?? []) {
    if (rows.some((row) => row.start < span.end && row.end > span.start)) continue;
    rows.push({ kind: 'no-words', start: span.start, end: span.end, words: [], inBand: null });
  }
  return rows.sort((a, b) => a.start - b.start);
}

/**
 * True when more than two thirds of the rows' words with a verdict sat mostly outside the band:
 * then no word is bold, since the few plain words would read as the marked ones (Sophie, #1287 item 1).
 */
export function mostlyOutside(rows: TranscriptRow[]) {
  const judged = rows.flatMap((row) => row.words).filter((word) => word.outside !== null);
  return judged.filter((word) => word.outside).length * 3 > judged.length * 2;
}

/**
 * How many of `rows`, from the first, a count of `most` holds, a "No words" row counting as half
 * a row (Sophie, #1287 item 3).
 */
export function rowsWithin(rows: TranscriptRow[], most: number) {
  let count = 0;
  let shown = 0;
  for (const row of rows) {
    count += row.kind === 'no-words' ? 0.5 : 1;
    if (count > most) break;
    shown += 1;
  }
  return shown;
}

/** True when the row holds a word of the person's edit that Whisper did not write there. */
export function rowEdited(row: TranscriptRow) {
  return row.words.some((word) => word.changed);
}

function count(n: number, one: string, many: string) {
  return n + ' ' + (n === 1 ? one : many);
}

/** "46 phrases, plus 2 parts with no words. You edited 1. Bold words sat mostly outside your band. Wavy underlines mark words Whisper was unsure of." */
export function transcriptCaption(rows: TranscriptRow[], edited = rows.filter(rowEdited).length) {
  const phrases = rows.filter((row) => row.kind === 'phrase').length;
  const silent = rows.length - phrases;
  const parts = [];
  if (phrases) parts.push(count(phrases, 'phrase', 'phrases'));
  if (silent)
    parts.push((phrases ? 'plus ' : '') + count(silent, 'part', 'parts') + ' with no words');
  let caption = parts.join(', ') + '.';
  if (edited) caption += ' You edited ' + edited + '.';
  if (rows.some((row) => row.words.some((word) => word.outside))) {
    caption += mostlyOutside(rows)
      ? ' Most words sat outside your band.'
      : ' Bold words sat mostly outside your band.';
  }
  if (rows.some((row) => row.words.some((word) => word.unsure)))
    caption += ' Wavy underlines mark words Whisper was unsure of.';
  return caption;
}
