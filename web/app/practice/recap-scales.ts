/*
 * The recap's pitch and resonance lines: each take median as a Standing band-scale against the
 * band the take was scored on. Live resonance has a band only in an enabled resonance exercise;
 * it is never placed against the profile's resonance band (#662).
 */
import { bandReading } from '../band-status';
import { bandScale } from '../components/band-scale';
import type { Contracts } from '../application/contracts';
import type * as L from '../practice-logic';
import { PITCH_MAX, PITCH_MIN, RES_MAX, RES_MIN } from './gauge-defs';
import { resonanceText } from './resonance-unit';

export interface RecapScaleInput {
  medianPitch: number | null;
  medianDispersion: number | null;
  pitchBand: L.Band | null;
  resonanceBand: L.Band | null;
  margins: Contracts['Targets']['near_margins'];
  resonanceUnit: string;
}

export function recapScales(input: RecapScaleInput): HTMLElement[] {
  const { medianPitch, medianDispersion, pitchBand, resonanceBand, margins } = input;
  return [
    bandScale({ metric: 'pitch', size: 'standing', label: 'Median pitch', value: medianPitch, band: pitchBand, unit: 'Hz',
      reading: bandReading('pitch', medianPitch, pitchBand, 'Hz', { marginSt: margins.pitch }), fallback: { min: PITCH_MIN, max: PITCH_MAX } }),
    bandScale({ metric: 'resonance', size: 'standing', label: 'Median live resonance', value: medianDispersion, band: resonanceBand, unit: 'Hz',
      reading: bandReading('resonance', medianDispersion, resonanceBand, 'Hz',
        { marginSt: margins.resonance, noBand: 'no band: live resonance is a rougher estimate' }),
      fallback: { min: RES_MIN, max: RES_MAX }, format: hz => resonanceText(hz, input.resonanceUnit) }),
  ];
}
