// The words every surface uses for a metric against its band: the value with its unit, the
// change since the previous recording and the one-sentence headline (Recordings' reading and
// Compare, Practice's recap).
import { bandStatusText, distanceText, type BandStatus } from './band-status';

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
}
export type DeltaKind = 'inside' | 'toward' | 'away' | 'steady' | 'plain';

/** A value with its unit: whole Hz, tenths of a centimeter or semitone ("223 Hz", "4.2 ST"). */
export function valueText(value: number, unit: string) {
  return (unit === 'Hz' ? Math.round(value) : value.toFixed(1)) + ' ' + unit;
}

function outside(value: number, band: { low: number; high: number }) {
  return value < band.low ? band.low - value : value > band.high ? value - band.high : 0;
}

export function mdc95Hz(metric: 'pitch' | 'resonance', durationSeconds: number) {
  // benchmarks/NO_CHANGE.md gives MDC95 in Hz at 3.7 s (same sentence) and 48 s (eight
  // sentences). Interpolate as a power law: short^(1 - weight) * long^weight, where
  // weight = log(duration / 3.7) / log(48 / 3.7). Clamp to the measured duration range.
  const duration = Math.max(3.7, Math.min(48, durationSeconds));
  const weight = Math.log(duration / 3.7) / Math.log(48 / 3.7);
  const [short, long] = metric === 'pitch' ? [26.6, 7.56] : [157, 94];
  return short ** (1 - weight) * long ** weight;
}

/**
 * The change since the previous recording as distance to the band. Without a band it is the raw
 * change. Expressiveness has no repeatability threshold, so Compare shows only its reading.
 */
function deltaChange(
  read: MetricRead,
  absoluteChangeHz: number,
  durationSeconds: number
): { kind: DeltaKind; change: string } | null {
  if (read.value == null || read.prior == null || read.metric === 'expressiveness') return null;
  if (absoluteChangeHz < mdc95Hz(read.metric, durationSeconds))
    return { kind: 'steady', change: 'steady' };
  if (!read.band) {
    const raw = distanceText(Math.abs(read.value - read.prior), read.unit);
    return {
      kind: 'plain',
      change: raw ? raw + (read.value > read.prior ? ' higher' : ' lower') : 'steady',
    };
  }
  const now = outside(read.value, read.band),
    before = outside(read.prior, read.band);
  if (now === 0 && before > 0) return { kind: 'inside', change: 'moved inside' };
  const moved = distanceText(Math.abs(before - now), read.unit);
  if (!moved) return { kind: 'steady', change: 'steady' };
  return now < before
    ? { kind: 'toward', change: moved + ' toward your band' }
    : { kind: 'away', change: moved + ' further from your band' };
}

/**
 * The change since the previous recording, as distance to the band: "21 Hz toward your band
 * since last time", "4 Hz further from your band since last time", "moved inside since last
 * time", "steady since last time". Without a band it is the raw change in plain words ("11 Hz
 * higher than last time"). `since` names the earlier recording ("Oct 9" in Compare). Null
 * without both values.
 */
export function deltaWords(
  read: MetricRead,
  absoluteChangeHz: number,
  durationSeconds: number,
  since = 'last time'
): { kind: DeltaKind; text: string } | null {
  const delta = deltaChange(read, absoluteChangeHz, durationSeconds);
  if (!delta) return null;
  const raw = delta.kind === 'plain' && delta.change !== 'steady';
  return { kind: delta.kind, text: delta.change + (raw ? ' than ' : ' since ') + since };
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
    phrase: bandStatusText(read.status as BandStatus, read.unit),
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
