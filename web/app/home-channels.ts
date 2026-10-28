import * as D from './descriptors';
import type * as M from './home-math';
import { bandStatus, type BandStatus } from './band-status';
import * as SL from './settings-logic';
import type { Contracts } from './application/contracts';

export interface ChannelReading {value: number | null | undefined; unit: string; digits: number; band: M.Range | null}
export interface Channel {key: string; label: string; unit: string; digits: number; min: number; max: number; target?: string; band?: M.Range}

export function fmt(value: number | null | undefined, digits?: number) {
  if (value == null || isNaN(value)) return "—";
  return Number(value).toFixed(digits == null ? 0 : digits);
}

// ── the standing-strip / progress channels (canonical default per family) ──
// Keys + labels come from the shared headline list (descriptors.ts) —
// the same set Studio's key numbers and the server's headlines use; only
// the per-channel display extras (units, scales, digits) live here.
export var CHANNEL_DISPLAY: Record<string, Channel> = {
  f0: { key: "f0", label: "Pitch", unit: "Hz", target: "pitch", min: 90, max: 260, digits: 0 },
  formant_dispersion: { key: "formant_dispersion", label: "Resonance", unit: "Hz", target: "resonance", min: 950, max: 1350, digits: 0 },
  pitch_expressiveness: {
    key: "pitch_expressiveness", label: "Expressiveness", unit: "ST",
    target: "expressiveness",
    band: [3, 6], // legacy fallback for payloads without the served band
    min: 0,
    max: 8,
    digits: 1,
  },
};
export var CHANNELS = D.HEADLINE_METRICS.map(m => ({...CHANNEL_DISPLAY[m.key], key: m.key, label: m.label}));
export var SIMILARITY_CHANNEL: Channel = {
  min: 0, max: 1,
  key: "speaker_similarity",
  label: "Voice similarity",
  unit: "",
  digits: 2,
};

export function channelByKey(key: string) {
  if (key === SIMILARITY_CHANNEL.key) return SIMILARITY_CHANNEL;
  return CHANNELS.filter(function (c) { return c.key === key; })[0] || null;
}

// The server-resolved band (overrides applied) wins; a channel's static
// band is only the fallback for payloads that predate it being served.
export function channelBand(channel: Channel, targets: NonNullable<Contracts['SessionList']['targets']>): M.Range | null {
  if (!channel.target || !targets
      || !Object.prototype.hasOwnProperty.call(targets, channel.target)) {
    return channel.band || null;
  }
  var configured = targets[channel.target];
  return configured && configured.low != null && configured.high != null
    ? [configured.low, configured.high]
    : null;
}

// The resonance channel's numbers in the chosen display unit. dispersion Hz
// passes through unchanged (every other channel always does); vtl_cm is a
// monotonic-decreasing transform (17500/hz), so the band's endpoints SWAP under
// the inversion (shared settings-logic.ts resonanceBand).
export function channelDisplay(channel: Channel, value: number | null | undefined, band: M.Range | null, resonanceUnit: string): ChannelReading {
  if (channel.key !== "formant_dispersion" || resonanceUnit !== "vtl_cm") {
    return { value: value, unit: channel.unit, digits: channel.digits, band: band };
  }
  var r = SL.resonanceReading(value, "vtl_cm");
  var b = band ? SL.resonanceBand({ low: band[0], high: band[1] }, "vtl_cm") : null;
  return { value: r.value, unit: r.unit, digits: r.digits, band: b ? [b.low, b.high] : null };
}

// The tile caption's band status. The state comes from the raw reading and
// band, because near margins are semitones of Hz; the side and distance come
// from the values the tile shows, because vocal-tract length in cm runs
// opposite to Hz (a reading over the Hz band is under the cm band). null when
// there is no reading or no band to measure against.
export function channelStatus(channel: Channel, rawValue: number | null | undefined, rawBand: M.Range | null, d: ChannelReading, margins: NonNullable<Contracts['SessionList']['near_margins']>): BandStatus | null {
  if (!channel.target || !rawBand || !d.band) return null;
  var status = bandStatus(channel.target, rawValue, { low: rawBand[0], high: rawBand[1] }, margins[channel.target]);
  if (!status || status.state === "in") return status;
  var shown = bandStatus(channel.target, d.value, { low: d.band[0], high: d.band[1] });
  if (!shown || shown.side === null) return status;
  return { state: status.state, side: shown.side, distance: shown.distance };
}
