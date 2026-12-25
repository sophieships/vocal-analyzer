/*
 * The status pill: the shared status phrase in status ink on its status fill. The phrase and the
 * state come from bandReading in web/app/band-status.ts, the one rule every surface uses. Without
 * a band the pill carries its caption ("no band") in the neutral chip colors.
 */
import { el, setAttr, setText } from '../shared/dom-helpers';

export interface Range {
  low: number;
  high: number;
}
/** What the words call the range a value was read against: the learner's band or an exercise's own. */
export type RangeName = 'your band' | 'the target';
export interface BandReading {
  state: 'in' | 'near' | 'out' | 'none';
  side: 'under' | 'over' | null;
  text: string;
  /** The band's effective near boundary, or null without a band. */
  near: Range | null;
}

/** Writes `reading` into a pill built by `statusPill`; only what changed is written. */
export function setStatusPill(pill: HTMLElement, reading: BandReading) {
  setAttr(pill, 'data-status', reading.state);
  setText(pill, reading.text);
}

export function statusPill(reading: BandReading): HTMLElement {
  const pill = el('span', { class: 'va-status-pill' });
  setStatusPill(pill, reading);
  return pill;
}
