import * as L from '../practice-logic';
import type { GaugeDefinition } from './types';

// Fixed display range for the ring + trace axis — covers typical speaking f0
// (low-male through high-female fundamental); independent of the target band.
export const PITCH_MIN = 80, PITCH_MAX = 280;
// Resonance gauge range, in formant-dispersion Hz (the family's canonical
// default unit — never a 0-100 score). Wide enough for the live LPC
// estimator's spread and typical adult dispersion bands.
export const RES_MIN = 400, RES_MAX = 1600;

type GaugeSources = {
  takeBands(): { target: L.Band | null };
  pitchDisplay: ReturnType<typeof L.createFeedbackDisplay>;
  dispersionDisplay: ReturnType<typeof L.createRollingEstimate>;
};

// The gauges the ring block can carry (catalog: ring.allowed_fields). Each
// definition reads the live display and the take's bands through the sources
// Practice hands it, so the ring never holds a copy of either.
export function createGaugeDefs({ takeBands, pitchDisplay, dispersionDisplay }: GaugeSources): Record<string, GaugeDefinition> {
  return {
    f0: {
      key: "f0",
      title: "Live pitch",
      unit: "Hz",
      info: "Your speaking pitch — the fundamental frequency of your voice — right now. "
        + "The solid needle is the live value (watch it move with your intonation); the faint "
        + "hollow tick is your running median over the last few seconds, and keeping that median "
        + "inside the band is the real goal. The arc reads green inside your target band and amber "
        + "just outside; values far outside either edge read blue.",
      min: PITCH_MIN,
      max: PITCH_MAX,
      band: function () { return takeBands().target; },
      display: function () { return pitchDisplay; },
    },
    formant_dispersion: {
      key: "formant_dispersion",
      title: "Live resonance · dispersion",
      unit: "Hz",
      // Round the readout to 10 Hz: the live estimate's spread is tens of Hz,
      // so single-Hz digits would imply precision it doesn't have.
      round: 10,
      info: "Resonance, shown as formant dispersion — how tightly your vocal-tract resonances are "
        + "spaced. Lower reads as a longer, darker-sounding tract; higher as a shorter, brighter "
        + "one. The marker is a rolling median of the last few seconds, not the jumpy instant "
        + "reading (a low-confidence live estimate), and the shaded arc shows how much recent "
        + "readings spread. It shows “Stabilizing…” until enough voiced sound builds up.",
      min: RES_MIN,
      max: RES_MAX,
      display: function () { return dispersionDisplay; },
    },
  };
}
