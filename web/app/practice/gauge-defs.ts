import { evidence } from '../application/catalog.json';
import { bandReading } from '../band-status';
import { chip } from '../components/chip';
import { evidenceEntry } from '../components/evidence-tier';
import * as L from '../practice-logic';
import * as SL from '../settings-logic';
import type { BandReading } from '../components/status-pill';
import { ribbonPaths } from './contour-ribbon';
import type { Exercise, GaugeDefinition, PracticeState } from './types';

// The pitch domain without a band — covers typical speaking f0 (low-male
// through high-female fundamental).
export const PITCH_MIN = 80,
  PITCH_MAX = 280;
// The resonance gauge's domain, in formant-dispersion Hz (the family's canonical
// default unit — never a 0-100 score). Wide enough for the live LPC
// estimator's spread and typical adult dispersion bands.
export const RES_MIN = 400,
  RES_MAX = 1600;

type GaugeSources = {
  state: PracticeState;
  takeBands(this: void): { target: L.Band | null };
  /** The exercise the gauge shows: the take's while one runs, else the one picked. */
  exercise(): Exercise | null;
  pitchReading(this: void, value: number | null): BandReading;
  pitchDisplay: ReturnType<typeof L.createFeedbackDisplay>;
  dispersionDisplay: ReturnType<typeof L.createRollingEstimate>;
};

/** A pitch exercise whose prescribed points move (a glide, stair or intonation line), as opposed to one held note or a band. */
function movingContour(exercise: Exercise | null) {
  if (exercise?.metric !== 'pitch_hz' || exercise.separation_policy === 'band-only') return null;
  return new Set((exercise.targets ?? []).map((point) => point.value)).size > 1
    ? L.exerciseBand(exercise)
    : null;
}

export const RESONANCE_NO_BAND = 'Live resonance is a rougher estimate, so it has no band.';

/** The live F1–F3 resonance estimate's key in the evidence catalog, the tooltips and the docs links. */
export const LIVE_RESONANCE_KEY = 'resonance_f1_f3';

/** The live estimate's evidence tier as a chip beside a resonance name: the live gauge's and Resonance target's. */
export const liveResonanceTierChip = () =>
  chip({ text: evidenceEntry(evidence, LIVE_RESONANCE_KEY)!.label });

// The gauges the ring block can carry (catalog: ring.allowed_fields). Each
// definition reads the live display and the take's bands through the sources
// Practice hands it, so the gauge never holds a copy of either.
export function createGaugeDefs(sources: GaugeSources): Record<string, GaugeDefinition> {
  const { state, takeBands, pitchDisplay, dispersionDisplay, pitchReading } = sources;
  return {
    f0: {
      key: 'f0',
      title: 'Live pitch',
      unit: 'Hz',
      min: PITCH_MIN,
      max: PITCH_MAX,
      band: function () {
        return takeBands().target;
      },
      display: function () {
        return pitchDisplay;
      },
      reading: pitchReading,
      scale: () => ({
        band: takeBands().target,
        near: pitchReading(null).near,
        contour: movingContour(sources.exercise()),
        fallback: { min: PITCH_MIN, max: PITCH_MAX },
      }),
      trace: () => state.trace,
      ribbon: (domain, nowX) => {
        const exercise = sources.exercise();
        if (!movingContour(exercise)) return null;
        return {
          ...ribbonPaths(exercise!, state.contour.nowS ?? 0, domain, nowX),
          inside: !!state.contour.onPath,
        };
      },
    },
    formant_dispersion: {
      key: 'formant_dispersion',
      title: SL.RESONANCE_F1_F3_NAME,
      unit: 'Hz',
      // Round the readout to 10 Hz: the live estimate's spread is tens of Hz,
      // so single-Hz digits would imply precision it doesn't have.
      round: 10,
      min: RES_MIN,
      max: RES_MAX,
      display: function () {
        return dispersionDisplay;
      },
      reading: (value) =>
        bandReading('resonance', value, null, 'Hz', { noBand: RESONANCE_NO_BAND }),
      scale: () => ({
        band: null,
        near: null,
        contour: null,
        fallback: { min: RES_MIN, max: RES_MAX },
      }),
      trace: () => state.resonanceTrace,
    },
  };
}
