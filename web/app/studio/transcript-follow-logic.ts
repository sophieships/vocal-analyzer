/*
 * The numbers of following playback in the reading's transcript (RECORDINGS-COMPONENTS.md, Transcript
 * row; transcript-follow.ts applies them): the line holding the word being spoken sits a third of the
 * way down what follows it, the transcript's own window from 640 px or, on a phone, the band of the
 * page between the header and the docked timeline.
 */

/** How far down the followed window or band the playing line sits. */
const FOLLOW_AT = 1 / 3;

/** The keys that scroll a list or the page; pressing one while following stops it. */
export const SCROLL_KEYS: ReadonlySet<string> = new Set(['PageUp', 'PageDown', 'Home', 'End']);

/**
 * The scroll position of a window `height` px tall that puts a line `lineTop` px below the top of
 * its content a third of the way down, within 0 and `max`.
 */
export function followTop(lineTop: number, height: number, max: number): number {
  return Math.max(0, Math.min(max, Math.round(lineTop - height * FOLLOW_AT)));
}

/** How far the page scrolls to put a line whose top is at `lineTop` on screen a third of the way down the band. */
export function bandDelta(lineTop: number, band: { top: number; bottom: number }): number {
  return Math.round(lineTop - (band.top + (band.bottom - band.top) * FOLLOW_AT));
}

interface PillPlace {
  /** The edge of the window the pill sits at. */
  edge: 'top' | 'bottom';
  /** Which way the playing row is: up above the view, down below it, null in view. */
  arrow: 'up' | 'down' | null;
}

/**
 * Where "Follow playback" goes once the person has scrolled away: at the top pointing up when the
 * playing row is above the view, at the bottom pointing down when it is below, and at the bottom
 * with no arrow while it is in view.
 */
export function pillPlace(
  row: { top: number; bottom: number },
  view: { top: number; bottom: number }
): PillPlace {
  if (row.bottom <= view.top) return { edge: 'top', arrow: 'up' };
  if (row.top >= view.bottom) return { edge: 'bottom', arrow: 'down' };
  return { edge: 'bottom', arrow: null };
}

/**
 * The index of the word being spoken at `time` among a row's words in time order: the last word
 * started by then, which keeps its mark through the gap until the next word starts; -1 before the
 * first.
 */
export function spokenWord(words: readonly { start: number }[], time: number): number {
  let index = -1;
  for (let i = 0; i < words.length && words[i].start <= time; i++) index = i;
  return index;
}
