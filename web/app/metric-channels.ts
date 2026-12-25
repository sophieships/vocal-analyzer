import type * as M from './progress/trend-math';
import { bandReading, bandStatus, bandStatusText, type BandStatus } from './band-status';
import type { BandReading, Range } from './components/status-pill';
import type { MetricName, MetricRead } from './metric-words';
import * as SL from './settings-logic';
import type { Contracts } from './application/contracts';

interface ChannelReading {
  value: number | null | undefined;
  unit: string;
  digits: number;
  band: M.Range | null;
}
export interface Channel {
  key: string;
  label: string;
  unit: string;
  digits: number;
  min: number;
  max: number;
  target?: string;
  band?: M.Range;
}

// ── the standing / progress channels (canonical default per family) ──
// Units, scales and digits for the headline metrics the server serves.
export const CHANNEL_DISPLAY: Record<string, Channel> = {
  f0: { key: 'f0', label: 'Pitch', unit: 'Hz', target: 'pitch', min: 90, max: 260, digits: 0 },
  formant_dispersion: {
    key: 'formant_dispersion',
    label: 'Resonance',
    unit: 'Hz',
    target: 'resonance',
    min: 950,
    max: 1350,
    digits: 0,
  },
  pitch_expressiveness: {
    key: 'pitch_expressiveness',
    label: 'Expressiveness',
    unit: 'ST',
    target: 'expressiveness',
    band: [3, 6], // legacy fallback for payloads without the served band
    min: 0,
    max: 8,
    digits: 1,
  },
};
export const RESONANCE_SCALE_CHANNEL: Channel = {
  min: 0.8,
  max: 1.25,
  key: 'resonance_scale',
  label: 'Resonance scale',
  unit: '',
  digits: 2,
};
export const SIMILARITY_CHANNEL: Channel = {
  min: 0,
  max: 1,
  key: 'speaker_similarity',
  label: 'Voice similarity',
  unit: '',
  digits: 2,
};

// The server-resolved band (overrides applied) wins; a channel's static
// band is only the fallback for payloads that predate it being served.
export function channelBand(
  channel: Channel,
  targets: NonNullable<Contracts['SessionList']['targets']>
): M.Range | null {
  if (
    !channel.target ||
    !targets ||
    !Object.prototype.hasOwnProperty.call(targets, channel.target)
  ) {
    return channel.band || null;
  }
  const configured = targets[channel.target];
  return configured && configured.low != null && configured.high != null
    ? [configured.low, configured.high]
    : null;
}

// The resonance channel's numbers in the chosen display unit. dispersion Hz
// passes through unchanged (every other channel always does); vtl_cm is a
// monotonic-decreasing transform of Hz (settings-logic.ts vtlCm), so the band's endpoints SWAP under
// the inversion (shared settings-logic.ts resonanceBand).
function channelDisplay(
  channel: Channel,
  value: number | null | undefined,
  band: M.Range | null,
  resonanceUnit: string
): ChannelReading {
  if (channel.key !== 'formant_dispersion' || resonanceUnit !== 'vtl_cm') {
    return { value: value, unit: channel.unit, digits: channel.digits, band: band };
  }
  const r = SL.resonanceReading(value, 'vtl_cm');
  const b = band ? SL.resonanceBand({ low: band[0], high: band[1] }, 'vtl_cm') : null;
  return { value: r.value, unit: r.unit, digits: r.digits, band: b ? [b.low, b.high] : null };
}

// The tile caption's band status. The state comes from the raw reading and
// band, because near margins are semitones of Hz; the side and distance come
// from the values the tile shows, because apparent tract length in cm runs
// opposite to Hz (a reading over the Hz band is under the cm band). Lengths are
// rounded, so a reading just outside the band can equal its edge in cm; it keeps
// the cm side with no distance ("just over"). null when there is no reading or
// no band to measure against.
function channelStatus(
  channel: Channel,
  rawValue: number | null | undefined,
  rawBand: M.Range | null,
  d: ChannelReading,
  margins: NonNullable<Contracts['SessionList']['near_margins']>,
  tolerance?: number | null
): BandStatus | null {
  if (!channel.target || !rawBand || !d.band) return null;
  const status = bandStatus(
    channel.target,
    rawValue,
    { low: rawBand[0], high: rawBand[1] },
    margins[channel.target],
    tolerance
  );
  if (!status || status.side === null) return status;
  const shown = bandStatus(channel.target, d.value, { low: d.band[0], high: d.band[1] });
  if (!shown) return status;
  const side = shown.side ?? (status.side === 'under' ? 'over' : 'under');
  return { state: status.state, side: side, distance: shown.distance };
}

/** One headline metric read for a band-scale and the headline: the band and reading in the canonical unit, the read in the unit shown. */
export interface ChannelRead {
  read: MetricRead;
  band: Range | null;
  reading: BandReading;
}

/**
 * Reads the headline metric `key` (f0, formant_dispersion or pitch_expressiveness) against its
 * band. The reading's hero scales and Practice's recap word it the same way; `tolerance` adds the
 * band-edge state and `approx` (low confidence) puts "about" before the distance.
 */
export function channelRead(
  key: string,
  raw: number | null,
  prior: number | null,
  targets: NonNullable<Contracts['SessionList']['targets']>,
  margins: NonNullable<Contracts['SessionList']['near_margins']>,
  resonanceUnit: string,
  opts: { tolerance?: number | null; approx?: boolean } = {}
): ChannelRead {
  const channel = CHANNEL_DISPLAY[key];
  const metric = channel.target as MetricName;
  const rawBand = channelBand(channel, targets);
  const shown = channelDisplay(channel, raw, rawBand, resonanceUnit);
  const status = channelStatus(channel, raw, rawBand, shown, margins, opts.tolerance);
  const band = rawBand ? { low: rawBand[0], high: rawBand[1] } : null;
  const reading = bandReading(metric, raw, band, channel.unit, {
    marginSt: margins[metric],
    tolerance: opts.tolerance,
    approx: opts.approx,
  });
  if (status) reading.text = bandStatusText(status, shown.unit, opts.approx);
  const read: MetricRead = {
    metric: metric,
    unit: shown.unit,
    approx: opts.approx,
    status: status,
    value: shown.value ?? null,
    prior:
      prior == null ? null : (channelDisplay(channel, prior, rawBand, resonanceUnit).value ?? null),
    band: shown.band ? { low: shown.band[0], high: shown.band[1] } : null,
  };
  return { read: read, band: band, reading: reading };
}
