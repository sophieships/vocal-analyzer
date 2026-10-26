/*
 * The live snapshot reference's rules: which saved take Pin may use, and how a reference reads and
 * draws. Pure, so the DOM half (resonance-snapshot.ts) and its tests share them.
 */
import * as L from '../practice-logic';

export interface SavedTake {
  id: string; median_dispersion_hz?: number | null; timestamp?: string | null;
  dispersion_estimator?: string | null; chain_vowel?: string | null; chain_step?: number | null;
}
export interface Task { vowel: string | null; step: number | null }
export type Reference =
  | { source: 'none' }
  | { source: 'live'; median: number; lo: number | null; hi: number | null; task: Task; pitchHz: number | null }
  | { source: 'saved' | 'exploration'; median: number; recordId: string; takenAt: string | null; task: Task };
export interface ValueFormat { numeral(value: number): string; unit(): string }

export const taskOf = (record: SavedTake): Task => ({ vowel: record.chain_vowel ?? null, step: record.chain_step ?? null });
export const sameTask = (a: Task, b: Task) => a.vowel === b.vowel && a.step === b.step;
export const taskText = (task: Task) => task.vowel ? task.vowel + ', step ' + task.step : 'no vowel chain';

/** Pin's choices among `records`: the newest take of `task` and the newest of any other task, both from `estimator`. */
export function pinChoices(records: readonly SavedTake[], estimator: string, task: Task) {
  const ms = (record: SavedTake) => { const at = Date.parse(record.timestamp ?? ''); return Number.isNaN(at) ? -Infinity : at; };
  const read = records.filter(record => Number.isFinite(record.median_dispersion_hz));
  const eligible = read.filter(record => record.dispersion_estimator === estimator).sort((a, b) => ms(b) - ms(a));
  const matched = eligible.find(record => sameTask(taskOf(record), task)) ?? null;
  const other = eligible.find(record => !sameTask(taskOf(record), task)) ?? null;
  const reason = matched ? '' : !eligible.length
    ? read.length ? 'Pin needs a saved take from the current live estimator.' : 'Pin needs a saved take with a live resonance reading.'
    : 'Pin needs a saved take of ' + taskText(task) + '.';
  return { matched, other, reason };
}

const value = (median: number, format: ValueFormat) => format.numeral(median) + ' ' + format.unit();

function spread(lo: number, hi: number, format: ValueFormat) {
  const ends = [format.numeral(lo), format.numeral(hi)].sort((a, b) => parseFloat(a) - parseFloat(b));
  return ends.join('–') + ' ' + format.unit();
}

export function caption(reference: Reference, format: ValueFormat): string {
  if (reference.source === 'none') return '';
  const parts = reference.source === 'exploration' ? ['Exploration, not your current task', 'saved take']
    : ['Live snapshot reference', reference.source === 'live' ? null : 'saved take' + (reference.takenAt ? ' from ' + reference.takenAt : '')];
  parts.push(taskText(reference.task));
  if (reference.source === 'live' && reference.pitchHz !== null) parts.push('pitch near ' + Math.round(reference.pitchHz) + ' Hz');
  return [...parts, value(reference.median, format)].filter(Boolean).join(' · ');
}

export function announcement(reference: Reference, format: ValueFormat): string {
  if (reference.source === 'none') return 'Snapshot reference cleared';
  const varied = reference.source === 'live' && reference.lo !== null && reference.hi !== null
    ? '; the reading varied over ' + spread(reference.lo, reference.hi, format) : '';
  return (reference.source === 'live' ? 'Set ' : 'Pinned ') + caption(reference, format) + varied;
}

/** The arc over the frozen spread (a live reference only), just outside the ring track, and the tick at the median. */
export function shape(reference: Reference, ang: (v: number) => number, geometry: { cx: number; cy: number; r: number }) {
  if (reference.source === 'none') return null;
  const { cx, cy, r } = geometry;
  const arc = reference.source === 'live' && reference.lo !== null && reference.hi !== null
    ? L.describeArc(cx, cy, r + 12, ang(reference.lo), ang(reference.hi)) : '';
  const [inner, outer] = [L.polar(cx, cy, r - 15, ang(reference.median)), L.polar(cx, cy, r + 15, ang(reference.median))];
  return { arc, tick: { x1: inner.x.toFixed(1), y1: inner.y.toFixed(1), x2: outer.x.toFixed(1), y2: outer.y.toFixed(1) } };
}

