/*
 * The timeline's window, zoom and readings as pure functions (STUDIO.md, Reading item 5), so
 * timeline.ts only keeps state and paints. The view is a span of seconds kept around the
 * playhead; Phrase and Full are shortcuts to a span, and − and + step it by ZOOM_STEP between
 * MIN_SPAN_SECONDS and the whole recording. The caption and the cursor readout read the
 * transcript rows (transcript-rows-logic.ts) and the smoothed contours (timeline-math.ts).
 */
import type { TargetBandView } from '../application/generated';
import { bandReading } from '../band-status';
import { domainFor } from '../components/band-domain';
import type { Domain } from '../components/band-domain';
import type { BandReading } from '../components/status-pill';
import type { Series } from './timeline-math';
import type { RowWord, TranscriptRow } from './transcript-rows-logic';

export type Zoom = 'phrase' | 'full';
export interface View { start: number; end: number }

/** The Phrase shortcut's span. */
export const PHRASE_SECONDS = 12;
/** The narrowest span + reaches, and the Phrase span of a phone's docked timeline: about 95 px per second there. */
export const MIN_SPAN_SECONDS = 4;
/** One − or + press widens or narrows the span by this factor. */
export const ZOOM_STEP = 1.5;
/** At this many px per second and above the words lane shows words; below it, one block per phrase. */
export const WORDS_PX_PER_SECOND = 40;
/** The cursor readout reads a contour frame within this many seconds of the cursor. */
export const READ_WINDOW_SECONDS = 0.1;

/** The span the Phrase or Full shortcut sets for a recording of `duration` seconds; `compact` is the phone's docked timeline. */
export function spanFor(zoom: Zoom, duration: number, compact = false) {
  return zoom === 'full' ? duration : Math.min(compact ? MIN_SPAN_SECONDS : PHRASE_SECONDS, duration);
}

/** The span after a − press (direction −1, wider) or a + press (1, narrower), clamped to the recording. */
export function zoomSpan(span: number, direction: -1 | 1, duration: number) {
  const next = direction < 0 ? span * ZOOM_STEP : span / ZOOM_STEP;
  return Math.max(Math.min(MIN_SPAN_SECONDS, duration), Math.min(duration, next));
}

/** Which shortcut a span shows as pressed: Full for the whole recording, Phrase for anything narrower. */
export function zoomOf(span: number, duration: number): Zoom {
  return span >= duration ? 'full' : 'phrase';
}

/** The window of `span` seconds around `cursor`: centred on it, clamped to the recording. */
export function viewFor(cursor: number, span: number, duration: number): View {
  if (!(duration > 0) || span >= duration) return { start: 0, end: Math.max(0, duration || 0) };
  const start = Math.max(0, Math.min(duration - span, cursor - span / 2));
  return { start, end: start + span };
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
export function wordAt(rows: TranscriptRow[], time: number): RowWord | null {
  for (const row of rows) {
    if (time < row.start) break;
    if (time > row.end) continue;
    for (const word of row.words) if (time >= word.start && time <= word.end) return word;
  }
  return null;
}

/**
 * The header's caption: "Whole take, 5:40" at Full; "Phrase 35, 3:47 to 3:52" when the playhead
 * is in a phrase; otherwise the window, "3:46 to 3:53". `short` (the phone) names the window only.
 */
export function caption(rows: TranscriptRow[], cursor: number, view: View, duration: number, clock: (s: number) => string, short = false) {
  if (view.end - view.start >= duration) return 'Whole take, ' + clock(duration);
  const phrase = short ? null : phraseAt(rows, cursor);
  if (phrase) return 'Phrase ' + phrase.index + ', ' + clock(phrase.row.start) + ' to ' + clock(phrase.row.end);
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
    if (value != null && gap <= bestGap) { best = value; bestGap = gap; }
  }
  return best;
}

export interface Readout {
  time: string;
  word: string | null;
  /** The pitch with its band status ("172 Hz", "inside your band"); the state colours the value. */
  pitch: { text: string; status: string | null; state: BandReading['state'] } | null;
  resonance: string | null;
}

/** What the cursor readout says at `time`; `resonanceText` formats the dispersion in the unit shown. */
export function readoutAt(
  time: number, rows: TranscriptRow[], pitch: Series, resonance: Series, band: TargetBandView | null | undefined,
  resonanceText: (hz: number) => string,
): Readout {
  const hz = valueAt(pitch, time);
  const disp = valueAt(resonance, time);
  let read: Readout['pitch'] = null;
  if (hz != null) {
    const reading = band && band.low != null && band.high != null ? bandReading('pitch', hz, { low: band.low, high: band.high }, 'Hz') : null;
    read = { text: Math.round(hz) + ' Hz', status: reading ? reading.text : null, state: reading ? reading.state : 'none' };
  }
  return { time: clockTenths(time), word: wordAt(rows, time)?.text ?? null, pitch: read, resonance: disp == null ? null : resonanceText(disp) };
}

/**
 * A lane's value axis: the band-scale's scale rule (D10), the band plus one band width on each
 * side; without a band, the values drawn plus a tenth of their spread on each side (a constant
 * value gets one unit each side); null with nothing to draw. `extent` is [lowest, highest].
 */
export function laneDomain(band: { low: number; high: number } | null, extent: number[]): Domain | null {
  if (band && band.low < band.high) return domainFor(band, { fallback: { min: band.low, max: band.high } });
  if (extent.length < 2) return null;
  const [lo, hi] = extent;
  if (!(hi > lo)) return { min: lo - 1, max: hi + 1 };
  const pad = (hi - lo) / 10;
  return { min: lo - pad, max: hi + pad };
}
