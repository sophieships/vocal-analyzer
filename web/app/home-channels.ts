import * as D from './descriptors';
import type * as M from './home-math';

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
