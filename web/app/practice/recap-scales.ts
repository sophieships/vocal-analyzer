/*
 * The recap's Standings: the take's median pitch as a band-scale against the band the take was
 * scored on, and its live resonance only in an enabled resonance exercise, against that exercise's
 * band; it is never placed against the profile's resonance band.
 */
import { bandReading } from '../band-status';
import { bandScale } from '../components/band-scale';
import type { RangeName } from '../components/status-pill';
import type { Contracts } from '../application/contracts';
import type * as L from '../practice-logic';
import { PITCH_MAX, PITCH_MIN, RES_MAX, RES_MIN } from './gauge-defs';
import { resonanceText } from './resonance-unit';

export interface RecapScaleInput {
  medianPitch: number | null;
  medianDispersion: number | null;
  pitchBand: L.Band | null;
  pitchRange: RangeName;
  resonanceBand: L.Band | null;
  margins: Contracts['Targets']['near_margins'];
  resonanceUnit: string;
}

export function recapScales(input: RecapScaleInput): HTMLElement[] {
  const { medianPitch, medianDispersion, pitchBand, resonanceBand, margins } = input;
  const scales = [
    bandScale({
      metric: 'pitch',
      size: 'standing',
      label: 'Pitch',
      value: medianPitch,
      band: pitchBand,
      unit: 'Hz',
      reading: bandReading('pitch', medianPitch, pitchBand, 'Hz', {
        marginSt: margins.pitch,
        range: input.pitchRange,
      }),
      fallback: { min: PITCH_MIN, max: PITCH_MAX },
    }),
  ];
  if (resonanceBand)
    scales.push(
      bandScale({
        metric: 'resonance',
        size: 'standing',
        label: 'Median live resonance',
        value: medianDispersion,
        band: resonanceBand,
        unit: 'Hz',
        reading: bandReading('resonance', medianDispersion, resonanceBand, 'Hz', {
          marginSt: margins.resonance,
          range: 'the target',
        }),
        fallback: { min: RES_MIN, max: RES_MAX },
        format: (hz) => resonanceText(hz, input.resonanceUnit),
      })
    );
  return scales;
}
