/*
 * The reading's unit as pure numbers (STUDIO.md, Reading items 1, 4 and 5; brief answer 1 and frame
 * correction 6 of 30 Oct 2026): from 640 px the transcript window, the timeline and its transport
 * fill one window height. The window shows ROWS transcript rows; when the unit is taller than the
 * window the gaps between the lanes narrow to TIGHT_GAP, then the lanes shrink to their floors, then
 * rows go down to MIN_ROWS, then the half row, the cue that the list scrolls (Sophie, #1287 item 4,
 * 3 Nov 2026). Room left over grows the lanes up to MAX_SCALE. A
 * scaled lane is rounded down, so the unit never runs past the window. A phone docks a compact
 * timeline instead, or shows one in the page when the take has no transcript.
 */

/** The canvas's fixed parts: the first lane's name above it, the words lane and the time axis. */
export const LABEL_H = 20;
export const WORDS_H = 28;
const AXIS_H = 22;

/** How the canvas stacks its lanes; `compact` (the phone) names each lane inside its top-left. */
export interface LaneLayout {
  pitch: number;
  resonance: number;
  gap: number;
  compact: boolean;
}

export const DESKTOP_LANES: LaneLayout = { pitch: 150, resonance: 110, gap: 36, compact: false };
export const PHONE_LANES: LaneLayout = { pitch: 56, resonance: 48, gap: 12, compact: true };
const LANE_FLOORS = { pitch: 100, resonance: 72 };
/** Below full height the lanes stand this far apart: a lane's name and no more. */
const TIGHT_GAP = LABEL_H;
/** A phone's timeline in the page, for a take without a transcript to dock beside: the lanes at their floors. */
export const PHONE_FLOW_LANES: LaneLayout = { ...LANE_FLOORS, gap: TIGHT_GAP, compact: false };
const MAX_SCALE = 1.4;

/** The transcript window's rows: seven where the window has room, never fewer than four. */
export const ROWS = 7;
const MIN_ROWS = 4;
const ROW_PX = 56;
const ROW_GAP_PX = 4;

/** The canvas's height for a layout; without `words` (a take with no transcript) the words lane and the gap before it are left out. */
export function canvasHeight(layout: LaneLayout, words = true) {
  return (
    (layout.compact ? 0 : LABEL_H) +
    layout.pitch +
    layout.gap +
    layout.resonance +
    (words ? layout.gap + WORDS_H : 0) +
    AXIS_H
  );
}

/**
 * The rows window's height: its rows' own height `content`, up to the window's most, `rows` rows of
 * 56 px with the gap before the next and, with `cut`, half of it. `content` is every row at 56 px
 * unless measured; a phrase on two lines makes its row taller.
 */
export function windowHeight(
  rows: number,
  rowCount: number,
  cut = true,
  content = rowCount * ROW_PX + (rowCount - 1) * ROW_GAP_PX
) {
  if (rowCount <= 0) return 0;
  return Math.min(content, (rows + (cut ? 0.5 : 0)) * ROW_PX + rows * ROW_GAP_PX);
}

export interface UnitInput {
  /** The window's height in px. */
  height: number;
  /** The unit's height less the rows window and the canvas: headers, paddings, the transport. */
  chrome: number;
  /** The transcript's rows; 0 without a transcript. */
  rowCount: number;
  /** The rows' own height, every row laid out (the list's scrollHeight); rows of 56 px when left out. */
  rowsHeight?: number;
}
/** `cut`: the window shows half of the row after its last when more follow. */
export interface UnitLayout {
  rows: number;
  cut: boolean;
  lanes: LaneLayout;
}

/** The rows and the lanes that fit the unit into `height`, or the floors when nothing fits. */
export function unitLayout({ height, chrome, rowCount, rowsHeight }: UnitInput): UnitLayout {
  const full = DESKTOP_LANES.pitch + DESKTOP_LANES.resonance;
  const room = (rows: number, gap: number, cut = true) =>
    height -
    chrome -
    windowHeight(rows, rowCount, cut, rowsHeight) -
    canvasHeight({ pitch: 0, resonance: 0, gap, compact: false }, rowCount > 0);
  if (room(ROWS, DESKTOP_LANES.gap) >= full) {
    const scale = Math.min(MAX_SCALE, room(ROWS, DESKTOP_LANES.gap) / full);
    return {
      rows: ROWS,
      cut: true,
      lanes: {
        ...DESKTOP_LANES,
        pitch: Math.floor(DESKTOP_LANES.pitch * scale),
        resonance: Math.floor(DESKTOP_LANES.resonance * scale),
      },
    };
  }
  // The gaps, two or, with no words lane, one, give up their room before the lanes do.
  const gaps = room(ROWS, 0);
  const gapCount = rowCount > 0 ? 2 : 1;
  if (gaps - full >= gapCount * TIGHT_GAP) {
    return {
      rows: ROWS,
      cut: true,
      lanes: { ...DESKTOP_LANES, gap: Math.floor((gaps - full) / gapCount) },
    };
  }
  const floors = LANE_FLOORS.pitch + LANE_FLOORS.resonance;
  // Rows beyond the transcript's own count would not shorten the window. Under the floors rows go
  // first, down to MIN_ROWS, and then the half row.
  let rows = Math.max(MIN_ROWS, Math.min(ROWS, rowCount));
  let cut = true;
  while (room(rows, TIGHT_GAP, cut) < floors) {
    if (rows > MIN_ROWS) rows--;
    else if (cut) cut = false;
    else break;
  }
  const scale = room(rows, TIGHT_GAP, cut) / full;
  return {
    rows,
    cut,
    lanes: {
      pitch: Math.max(LANE_FLOORS.pitch, Math.floor(DESKTOP_LANES.pitch * scale)),
      resonance: Math.max(LANE_FLOORS.resonance, Math.floor(DESKTOP_LANES.resonance * scale)),
      gap: TIGHT_GAP,
      compact: false,
    },
  };
}
