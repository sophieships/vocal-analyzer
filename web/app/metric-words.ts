import { bandStatusText, type BandStatus } from './band-status';

export type MetricName = 'pitch' | 'resonance' | 'expressiveness';
/**
 * One metric of the latest recording as the surfaces word it, every number in the unit shown ("Hz",
 * "cm" or "ST"): the value, the previous recording's value, the band and the band status (its
 * state classified in the canonical unit, its side and distance in the shown one).
 */
export interface MetricRead {
  metric: MetricName;
  value: number | null;
  prior: number | null;
  band: { low: number; high: number } | null;
  status: BandStatus | null;
  unit: string;
  /** Low confidence: "about" goes before the distance. */
  approx?: boolean;
}
/** A value with its unit: whole Hz, tenths of a centimeter or semitone ("223 Hz", "4.2 ST"). */
export function valueText(value: number, unit: string) {
  return (unit === 'Hz' ? Math.round(value) : value.toFixed(1)) + ' ' + unit;
}

function listText(names: string[]) {
  return names.length < 2
    ? names.join('')
    : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
}

/** Items with the same key, in the order each key first appears. */
function grouped<T extends { metric: MetricName }>(items: T[], key: (item: T) => string): T[][] {
  const groups = new Map<string, T[]>();
  items.forEach((item) => {
    const at = key(item);
    groups.set(at, [...(groups.get(at) || []), item]);
  });
  return [...groups.values()];
}

function names(group: Array<{ metric: MetricName }>) {
  return listText(group.map((item) => item.metric));
}

/**
 * The headline about a recording: the status of every metric that has a band,
 * none dropped, metrics with the same phrase in one clause. "Your pitch and expressiveness sat
 * inside your bands; your resonance sat 46 Hz under your band." All inside: "Your pitch,
 * resonance and expressiveness all sat inside your bands." Tracking only (no band): "Your
 * pitch was 223 Hz and your resonance 1129 Hz." Null when there is nothing to say.
 */
export function headline(reads: MetricRead[]): string | null {
  const banded = reads.filter((read) => read.status);
  if (!banded.length) {
    const named = reads.filter((read) => read.value != null && read.metric !== 'expressiveness');
    if (!named.length) return null;
    return (
      'Your ' +
      named
        .map(
          (read, i) =>
            read.metric + (i ? ' ' : ' was ') + valueText(read.value as number, read.unit)
        )
        .join(' and your ') +
      '.'
    );
  }
  const phrased = banded.map((read) => ({
    metric: read.metric,
    phrase: bandStatusText(read.status as BandStatus, read.unit, read.approx),
  }));
  const groups = grouped(phrased, (item) => item.phrase);
  const together =
    groups.length === 1 && banded.length > 1 ? (banded.length === 2 ? ' both' : ' all') : '';
  const text = groups
    .map(
      (g) =>
        'your ' +
        names(g) +
        together +
        ' sat ' +
        (g.length > 1 ? g[0].phrase.replace(/your band$/, 'your bands') : g[0].phrase)
    )
    .join('; ');
  return text.charAt(0).toUpperCase() + text.slice(1) + '.';
}
