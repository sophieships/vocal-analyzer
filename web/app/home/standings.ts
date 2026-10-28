/*
 * Home's three standings (HOME.md, Hierarchy 1): Pitch, Resonance and Expressiveness of the latest
 * recording, each a Standing band-scale with its status phrase and the Delta since the previous
 * recording, and the same deltas as the one "Since last time" line a phone shows in their place.
 * Positions stay canonical (Hz or ST); resonance numbers and phrases follow the resonance-unit
 * preference.
 */
import { bandScale } from '../components/band-scale';
import { delta } from '../components/delta';
import type { Range } from '../components/status-pill';
import { CHANNEL_DISPLAY, channelRead } from '../home-channels';
import * as HL from '../home-logic';
import * as SL from '../settings-logic';
import { el } from '../shared/dom-helpers';
import type { Contracts } from '../application/contracts';

type Session = Contracts['SessionList']['items'][number];
type Underlay = Array<Range & { label: string }>;
export interface StandingsInput {
  sessions: Session[];
  targets: NonNullable<Contracts['SessionList']['targets']>;
  nearMargins: NonNullable<Contracts['SessionList']['near_margins']>;
  resonanceUnit: string;
  /** Reference ranges per metric, only while Home's reference ranges are on. */
  underlay: Record<string, Underlay> | null;
}
export interface Standing { read: HL.MetricRead; node: HTMLElement }

const KEYS = ['f0', 'formant_dispersion', 'pitch_expressiveness'];

function priorValue(key: string, sessions: Session[]) {
  for (const session of sessions.slice(1)) {
    const value = session.headlines?.[key];
    if (value != null && isFinite(value)) return value;
  }
  return null;
}

/** The latest recording's three metrics, read and drawn. Without a recording the scales have no dot. */
export function standings(input: StandingsInput): Standing[] {
  return KEYS.map(key => {
    const channel = CHANNEL_DISPLAY[key];
    const metric = channel.target as HL.HomeMetric;
    const raw = input.sessions[0]?.headlines?.[key] ?? null;
    const { read, band, reading } = channelRead(key, raw, priorValue(key, input.sessions), input.targets, input.nearMargins, input.resonanceUnit);
    const cm = read.unit === 'cm';
    const words = HL.deltaWords(read);
    const node = el('div', { class: 'va-standing', attrs: { 'data-metric': metric }, children: [
      bandScale({
        metric, size: 'standing', label: channel.label, value: raw, band, reading, unit: channel.unit,
        fallback: { min: channel.min, max: channel.max },
        format: cm ? (hz: number) => HL.valueText(SL.vtlCm(hz) ?? 0, 'cm') : undefined,
        underlay: input.underlay?.[metric],
      }),
      words ? delta(words) : null,
    ] });
    return { read, node };
  });
}

/** "Since last time: resonance 21 Hz toward your band; pitch and expressiveness steady.", or null without a delta. */
export function deltaLine(reads: HL.MetricRead[]): HTMLElement | null {
  const clauses = HL.sinceLastTime(reads);
  if (!clauses.length) return null;
  const line = el('p', { class: 'va-deltas', text: 'Since last time: ' });
  clauses.forEach((clause, i) => line.append(...(i ? ['; '] : []), delta({ ...clause, tag: 'span' })));
  line.append('.');
  return line;
}
