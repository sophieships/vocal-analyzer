/*
 * The reading's unit as pure numbers (STUDIO.md, Reading items 1, 4 and 5; brief answer 1 and frame
 * correction 6 of 30 Oct 2026): from 640 px the transcript window, the timeline and its transport
 * fill one window height. The window shows ROWS transcript rows; when the unit is taller than the
 * window the gaps between the lanes narrow to TIGHT_GAP, then the lanes shrink to their floors, then
 * the half row goes, then rows, down to MIN_ROWS. Room left over grows the lanes up to MAX_SCALE. A
 * phone docks a compact timeline instead.
 */

/** The canvas's fixed parts: the first lane's name above it, the words lane and the time axis. */
export const LABEL_H = 20;
export const WORDS_H = 28;
export const AXIS_H = 22;

/** How the canvas stacks its lanes; `compact` (the phone) names each lane inside its top-left. */
export interface LaneLayout { pitch: number; resonance: number; gap: number; compact: boolean }

export const DESKTOP_LANES: LaneLayout = { pitch: 150, resonance: 110, gap: 36, compact: false };
export const PHONE_LANES: LaneLayout = { pitch: 56, resonance: 48, gap: 12, compact: true };
export const LANE_FLOORS = { pitch: 100, resonance: 72 };
/** Below full height the lanes stand this far apart: a lane's name and no more. */
export const TIGHT_GAP = LABEL_H;
export const MAX_SCALE = 1.4;

/** The transcript window's rows: seven where the window has room, never fewer than four. */
export const ROWS = 7;
export const MIN_ROWS = 4;
export const ROW_PX = 56;
export const ROW_GAP_PX = 4;

/** The canvas's height for a layout. */
export function canvasHeight(layout: LaneLayout) {
  return (layout.compact ? 0 : LABEL_H) + layout.pitch + layout.gap + layout.resonance + layout.gap + WORDS_H + AXIS_H;
}

/** The rows window's height: `rows` rows, or every row when fewer; when more follow, the gap before the next and, with `cut`, half of it. */
export function windowHeight(rows: number, rowCount: number, cut = true) {
  const shown = Math.min(rows, rowCount);
  if (shown <= 0) return 0;
  const height = shown * ROW_PX + (shown - 1) * ROW_GAP_PX;
  return rowCount > rows ? height + ROW_GAP_PX + (cut ? ROW_PX / 2 : 0) : height;
}

export interface UnitInput {
  /** The window's height in px. */
  height: number;
  /** The unit's height less the rows window and the canvas: headers, paddings, the transport. */
  chrome: number;
  /** The transcript's rows; 0 without a transcript. */
  rowCount: number;
}
/** `cut`: the window shows half of the row after its last when more follow. */
export interface UnitLayout { rows: number; cut: boolean; lanes: LaneLayout }

/** The rows and the lanes that fit the unit into `height`, or the floors when nothing fits. */
export function unitLayout({ height, chrome, rowCount }: UnitInput): UnitLayout {
  const full = DESKTOP_LANES.pitch + DESKTOP_LANES.resonance;
  const room = (rows: number, gap: number, cut = true) => height - chrome - windowHeight(rows, rowCount, cut)
    - canvasHeight({ pitch: 0, resonance: 0, gap, compact: false });
  if (room(ROWS, DESKTOP_LANES.gap) >= full) {
    const scale = Math.min(MAX_SCALE, room(ROWS, DESKTOP_LANES.gap) / full);
    return { rows: ROWS, cut: true, lanes: { ...DESKTOP_LANES, pitch: Math.round(DESKTOP_LANES.pitch * scale), resonance: Math.round(DESKTOP_LANES.resonance * scale) } };
  }
  // The two gaps give up their room before the lanes do.
  const gaps = room(ROWS, 0);
  if (gaps - full >= 2 * TIGHT_GAP) {
    return { rows: ROWS, cut: true, lanes: { ...DESKTOP_LANES, gap: Math.floor((gaps - full) / 2) } };
  }
  const floors = LANE_FLOORS.pitch + LANE_FLOORS.resonance;
  // Rows beyond the transcript's own count would not shorten the window. Under the floors the half
  // row goes first, then a row, down to MIN_ROWS.
  let rows = Math.max(MIN_ROWS, Math.min(ROWS, rowCount));
  let cut = true;
  while (room(rows, TIGHT_GAP, cut) < floors) {
    if (cut) cut = false;
    else if (rows > MIN_ROWS) { rows--; cut = true; }
    else break;
  }
  const scale = room(rows, TIGHT_GAP, cut) / full;
  return { rows, cut, lanes: { pitch: Math.max(LANE_FLOORS.pitch, Math.round(DESKTOP_LANES.pitch * scale)),
    resonance: Math.max(LANE_FLOORS.resonance, Math.round(DESKTOP_LANES.resonance * scale)), gap: TIGHT_GAP, compact: false } };
}
