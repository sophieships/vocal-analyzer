import { bandReading } from '../band-status';
import * as L from '../practice-logic';
import type { BandReading } from '../components/status-pill';
import type { Exercise, GaugeDefinition, PracticeState } from './types';

// The pitch domain without a band — covers typical speaking f0 (low-male
// through high-female fundamental).
export const PITCH_MIN = 80, PITCH_MAX = 280;
// The resonance gauge's domain, in formant-dispersion Hz (the family's canonical
// default unit — never a 0-100 score). Wide enough for the live LPC
// estimator's spread and typical adult dispersion bands.
export const RES_MIN = 400, RES_MAX = 1600;

type GaugeSources = {
  state: PracticeState;
  takeBands(): { target: L.Band | null };
  /** The exercise the gauge shows: the take's while one runs, else the one picked. */
  exercise(): Exercise | null;
  pitchReading(value: number | null): BandReading;
  pitchDisplay: ReturnType<typeof L.createFeedbackDisplay>;
  dispersionDisplay: ReturnType<typeof L.createRollingEstimate>;
};

/** A pitch exercise whose prescribed points move (a glide, stair or intonation line), as opposed to one held note or a band. */
function movingContour(exercise: Exercise | null) {
  if (exercise?.metric !== 'pitch_hz' || exercise.separation_policy === 'band-only') return null;
  return new Set((exercise.targets ?? []).map(point => point.value)).size > 1 ? L.exerciseBand(exercise) : null;
}

export const RESONANCE_NO_BAND = 'no band: live resonance is a rougher estimate';

// The gauges the ring block can carry (catalog: ring.allowed_fields). Each
// definition reads the live display and the take's bands through the sources
// Practice hands it, so the gauge never holds a copy of either.
export function createGaugeDefs(sources: GaugeSources): Record<string, GaugeDefinition> {
  const { state, takeBands, pitchDisplay, dispersionDisplay, pitchReading } = sources;
  return {
    f0: {
      key: "f0",
      title: "Live pitch",
      unit: "Hz",
      info: "Your speaking pitch — the fundamental frequency of your voice — right now. "
        + "Higher pitch draws higher. The dot is the live value at the right-hand end of the last "
        + "8 seconds' line (watch it move with your intonation); the hollow ring is your running "
        + "median over the last few seconds, and keeping that median inside the band is the real "
        + "goal. The band fills while you are inside it; outside it, the edge you need to reach "
        + "lights up.",
      min: PITCH_MIN,
      max: PITCH_MAX,
      band: function () { return takeBands().target; },
      display: function () { return pitchDisplay; },
      reading: pitchReading,
      scale: () => ({ band: takeBands().target, near: pitchReading(null).near,
        contour: movingContour(sources.exercise()), fallback: { min: PITCH_MIN, max: PITCH_MAX } }),
      trace: () => state.trace,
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
        + "reading (a low-confidence live estimate), and the shaded ribbon shows how much recent "
        + "readings spread. It shows “Stabilizing…” until enough voiced sound builds up.",
      min: RES_MIN,
      max: RES_MAX,
      display: function () { return dispersionDisplay; },
      reading: value => bandReading('resonance', value, null, 'Hz', { noBand: RESONANCE_NO_BAND }),
      scale: () => ({ band: null, near: null, contour: null, fallback: { min: RES_MIN, max: RES_MAX } }),
      trace: () => state.resonanceTrace,
    },
  };
}
