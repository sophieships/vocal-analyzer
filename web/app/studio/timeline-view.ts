/*
 * The timeline's window, zoom and readings as pure functions (STUDIO.md, Reading item 5), so
 * timeline.ts only keeps state and paints. At Phrase the view fits the transcript row being
 * played (fitView); Full is the whole recording, and − and + step a span kept around the
 * playhead by ZOOM_STEP between MIN_SPAN_SECONDS and the whole recording. The phone's docked
 * timeline keeps a MIN_SPAN_SECONDS span around the playhead at Phrase. The caption and the
 * cursor readout read the transcript rows (transcript-rows-logic.ts) and the smoothed contours
 * (timeline-math.ts).
 */
import type { TargetBandView } from '../application/generated';
import { bandReading } from '../band-status';
import { domainFor } from '../components/band-domain';
import { clockSpan } from '../recordings-format';
import type { Domain } from '../components/band-domain';
import type { BandReading } from '../components/status-pill';
import type { Series } from './timeline-math';
import type { RowWord, TranscriptRow } from './transcript-rows-logic';

export type Zoom = 'phrase' | 'full';
export interface View {
  start: number;
  end: number;
}

/** The span around the playhead at Phrase when there are no rows to fit, and inside a row too long to fit. */
export const PHRASE_SECONDS = 12;
/** A fitted row's view reaches this far past each of its ends. */
const FIT_PAD_SECONDS = 0.5;
/** A row longer than this, with its pads, is not fitted: the view is PHRASE_SECONDS around the playhead, inside the row. */
const FIT_MAX_SECONDS = 20;
/** The narrowest span + reaches, and the Phrase span of a phone's docked timeline: about 95 px per second there. */
export const MIN_SPAN_SECONDS = 4;
/** One − or + press widens or narrows the span by this factor. */
const ZOOM_STEP = 1.5;
/** At this many px per second and above the words lane shows words; below it, one block per phrase. */
export const WORDS_PX_PER_SECOND = 40;
/** The cursor readout reads a contour frame within this many seconds of the cursor. */
const READ_WINDOW_SECONDS = 0.1;

/** The span the Phrase or Full shortcut sets for a recording of `duration` seconds; `compact` is the phone's docked timeline. */
export function spanFor(zoom: Zoom, duration: number, compact = false) {
  return zoom === 'full'
    ? duration
    : Math.min(compact ? MIN_SPAN_SECONDS : PHRASE_SECONDS, duration);
}

/** The span after a − press (direction −1, wider) or a + press (1, narrower), clamped to the recording. */
export function zoomSpan(span: number, direction: -1 | 1, duration: number) {
  const next = direction < 0 ? span * ZOOM_STEP : span / ZOOM_STEP;
  return Math.max(Math.min(MIN_SPAN_SECONDS, duration), Math.min(duration, next));
}

/** The window of `span` seconds around `cursor`: centered on it, clamped to the recording. */
export function viewFor(cursor: number, span: number, duration: number): View {
  if (!(duration > 0) || span >= duration) return { start: 0, end: Math.max(0, duration || 0) };
  const start = Math.max(0, Math.min(duration - span, cursor - span / 2));
  return { start, end: start + span };
}

/**
 * The time the phone's Phrase window centers on: the playhead, except before the first row, where
 * the window holds the row's start FIT_PAD_SECONDS inside its left edge, so a take that opens on
 * silence shows its first sound. The window moves with the playhead once it reaches that center.
 */
export function compactCenter(rows: readonly TranscriptRow[], time: number, span: number) {
  const first = rows[0];
  return first ? Math.max(time, first.start + span / 2 - FIT_PAD_SECONDS) : time;
}

/**
 * The row Phrase shows for the playhead at `time`: the row under it; just past a row's end, within
 * its pad, that row still; in a gap, the next row, so the phrase about to be heard is in view; after
 * the last row, the last. Null without rows.
 */
export function shownRow(rows: readonly TranscriptRow[], time: number): TranscriptRow | null {
  let previous: TranscriptRow | null = null;
  for (const row of rows) {
    if (time < row.start)
      return previous && time <= previous.end + FIT_PAD_SECONDS ? previous : row;
    if (time <= row.end) return row;
    previous = row;
  }
  return previous;
}

/**
 * The Phrase view (STUDIO.md, Reading item 5): the shown row (shownRow) from FIT_PAD_SECONDS before
 * its start to FIT_PAD_SECONDS after its end, widened about its middle to MIN_SPAN_SECONDS, kept
 * inside the recording. A row longer than FIT_MAX_SECONDS shows PHRASE_SECONDS around the playhead,
 * inside the row. Without rows, PHRASE_SECONDS around the playhead.
 */
export function fitView(rows: readonly TranscriptRow[], time: number, duration: number): View {
  const row = shownRow(rows, time);
  if (!row) return viewFor(time, PHRASE_SECONDS, duration);
  let start = row.start - FIT_PAD_SECONDS;
  let end = row.end + FIT_PAD_SECONDS;
  if (end - start > FIT_MAX_SECONDS) {
    start = Math.max(start, Math.min(end - PHRASE_SECONDS, time - PHRASE_SECONDS / 2));
    end = start + PHRASE_SECONDS;
  } else if (end - start < MIN_SPAN_SECONDS) {
    const middle = (start + end) / 2;
    start = middle - MIN_SPAN_SECONDS / 2;
    end = middle + MIN_SPAN_SECONDS / 2;
  }
  return viewFor((start + end) / 2, end - start, duration);
}

/** The phrase under `time`, numbered from 1 among the rows' phrases in time order; null between phrases. */
export function phraseAt(rows: TranscriptRow[], time: number) {
  let index = 0;
  for (const row of rows) {
    if (row.kind !== 'phrase') continue;
    index += 1;
    if (time >= row.start && time <= row.end) return { index, row };
  }
  return null;
}

/** The word under `time` among the rows, or null. */
function wordAt(rows: TranscriptRow[], time: number): RowWord | null {
  for (const row of rows) {
    if (time < row.start) break;
    if (time > row.end) continue;
    for (const word of row.words) if (time >= word.start && time <= word.end) return word;
  }
  return null;
}

/**
 * The header's caption: "Whole recording, 5:40" at Full; at Phrase the row in view, "Phrase 35, 3:47 to
 * 3:52" or "No words, 0:30 to 0:48"; zoomed with − and +, the phrase under the playhead, else the
 * window, "3:46 to 3:53". `short` (the phone) names the window only.
 */
export function caption(
  rows: TranscriptRow[],
  cursor: number,
  view: View,
  duration: number,
  clock: (s: number) => string,
  short = false,
  fitted = false
) {
  if (view.end - view.start >= duration) return 'Whole recording, ' + clock(duration);
  if (short) return clock(view.start) + ' to ' + clock(view.end);
  const row = fitted ? shownRow(rows, cursor) : (phraseAt(rows, cursor)?.row ?? null);
  if (row?.kind === 'no-words') return 'No words, ' + clockSpan(row.start, row.end, ' to ', clock);
  const phrase = row ? phraseAt(rows, (row.start + row.end) / 2) : null;
  if (phrase)
    return (
      'Phrase ' + phrase.index + ', ' + clockSpan(phrase.row.start, phrase.row.end, ' to ', clock)
    );
  return clock(view.start) + ' to ' + clock(view.end);
}

/** "3:47.4": minutes, seconds and tenths, for the readout's time. */
export function clockTenths(seconds: number) {
  const tenths = Math.max(0, Math.round(seconds * 10));
  const whole = Math.floor(tenths / 10);
  return Math.floor(whole / 60) + ':' + String(whole % 60).padStart(2, '0') + '.' + (tenths % 10);
}

/** The contour's value at `time`: the nearest frame within READ_WINDOW_SECONDS, null when none is voiced. */
export function valueAt(series: Series, time: number, window = READ_WINDOW_SECONDS): number | null {
  let best: number | null = null;
  let bestGap = window;
  for (const [t, value] of series) {
    if (t > time + window) break;
    const gap = Math.abs(t - time);
    if (value != null && gap <= bestGap) {
      best = value;
      bestGap = gap;
    }
  }
  return best;
}

export interface Readout {
  time: string;
  word: string | null;
  /** The pitch with its band status ("172 Hz", "inside your band"); the state colors the value. */
  pitch: { text: string; status: string | null; state: BandReading['state'] } | null;
  resonance: string | null;
}

/** What the cursor readout says at `time`; `resonanceText` formats the dispersion in the unit shown. */
export function readoutAt(
  time: number,
  rows: TranscriptRow[],
  pitch: Series,
  resonance: Series,
  band: TargetBandView | null | undefined,
  resonanceText: (hz: number) => string
): Readout {
  const hz = valueAt(pitch, time);
  const disp = valueAt(resonance, time);
  let read: Readout['pitch'] = null;
  if (hz != null) {
    const reading =
      band && band.low != null && band.high != null
        ? bandReading('pitch', hz, { low: band.low, high: band.high }, 'Hz')
        : null;
    read = {
      text: Math.round(hz) + ' Hz',
      status: reading ? reading.text : null,
      state: reading ? reading.state : 'none',
    };
  }
  return {
    time: clockTenths(time),
    word: wordAt(rows, time)?.text ?? null,
    pitch: read,
    resonance: disp == null ? null : resonanceText(disp),
  };
}

/**
 * A lane's value axis: the band-scale's scale rule (D10), the band plus one band width on each
 * side; without a band, the values drawn plus a tenth of their spread on each side (a constant
 * value gets one unit each side); null with nothing to draw. `extent` is [lowest, highest].
 */
export function laneDomain(
  band: { low: number; high: number } | null,
  extent: number[]
): Domain | null {
  if (band && band.low < band.high)
    return domainFor(band, { fallback: { min: band.low, max: band.high } });
  if (extent.length < 2) return null;
  const [lo, hi] = extent;
  if (!(hi > lo)) return { min: lo - 1, max: hi + 1 };
  const pad = (hi - lo) / 10;
  return { min: lo - pad, max: hi + pad };
}
