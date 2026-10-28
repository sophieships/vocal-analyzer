/*
 * Home's three standings (HOME.md, Hierarchy 1): Pitch, Resonance and Expressiveness of the latest
 * recording, each a Standing band-scale with its status phrase and the Delta since the previous
 * recording. Positions stay canonical (Hz or ST); resonance numbers and phrases follow the
 * resonance-unit preference.
 */
import { bandReading, bandStatusText } from '../band-status';
import { bandScale } from '../components/band-scale';
import { delta } from '../components/delta';
import type { Range } from '../components/status-pill';
import { CHANNEL_DISPLAY, channelBand, channelDisplay, channelStatus } from '../home-channels';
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
    const rawBand = channelBand(channel, input.targets);
    const shown = channelDisplay(channel, raw, rawBand, input.resonanceUnit);
    const prior = priorValue(key, input.sessions);
    const status = channelStatus(channel, raw, rawBand, shown, input.nearMargins);
    const band = rawBand ? { low: rawBand[0], high: rawBand[1] } : null;
    const reading = bandReading(metric, raw, band, channel.unit, { marginSt: input.nearMargins[metric] });
    if (status) reading.text = bandStatusText(status, shown.unit);
    const read: HL.MetricRead = {
      metric, unit: shown.unit, status,
      value: shown.value ?? null,
      prior: prior == null ? null : channelDisplay(channel, prior, rawBand, input.resonanceUnit).value ?? null,
      band: shown.band ? { low: shown.band[0], high: shown.band[1] } : null,
    };
    const cm = shown.unit === 'cm';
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
