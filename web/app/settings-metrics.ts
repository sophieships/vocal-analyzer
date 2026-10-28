// The three metrics with a band, as Settings presents them. `key` is the target_overrides and
// profile key; `catalogKey` is the metric's key in the evidence catalog, the docs links and a
// session's headlines. `scale` is the fixed scale the band editor draws (SETTINGS.md "Targets"),
// in the metric's canonical unit.
export interface BandMetric {
  key: 'pitch' | 'resonance' | 'expressiveness';
  name: string;
  detail: string;
  catalogKey: string;
  explanation: string;
  scale: { min: number; max: number };
}

export const METRICS: readonly BandMetric[] = [
  {
    key: 'pitch', name: 'Pitch', detail: 'median pitch', catalogKey: 'f0',
    explanation: 'How high or low your voice sits, as the middle of your speaking pitch across a recording.',
    scale: { min: 80, max: 320 },
  },
  {
    key: 'resonance', name: 'Resonance', detail: 'formant dispersion', catalogKey: 'formant_dispersion',
    explanation: 'How bright or dark your voice sounds, as one number for a whole recording. Higher is brighter. '
      + 'You can show it in centimetres of vocal tract instead, under Display; it is the same measurement.',
    scale: { min: 900, max: 1500 },
  },
  {
    key: 'expressiveness', name: 'Expressiveness', detail: 'pitch variation', catalogKey: 'pitch_expressiveness',
    explanation: 'How much your pitch moves while you speak, in semitones. It has no reference ranges.',
    scale: { min: 0, max: 10 },
  },
];

/** The resonance scale in centimetres of vocal tract, short to long. */
export const RESONANCE_CM_SCALE = { min: 11.5, max: 19.5 };
