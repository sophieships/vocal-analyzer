import * as L from '../practice-logic';
import * as SL from '../settings-logic';
import type { GaugeDefinition } from './types';

// Resonance reads out in Hz or as apparent tract length in cm. The gauge axis stays in Hz.
// The spoken live-region readout uses the visible numeral and unit.
function isResCm(def: GaugeDefinition, unit: string) {
  return def.key === 'formant_dispersion' && unit === 'vtl_cm';
}
export function gaugeUnitLabel(def: GaugeDefinition, unit: string) {
  return def.key === 'formant_dispersion' ? SL.resonanceUnitLabel(unit) : def.unit;
}
/** The gauge's big readout: dispersion Hz rounded to the def's step, or VTL cm to one decimal; "—" without a value. */
export function gaugeNumeralText(
  def: GaugeDefinition,
  value: number | null | undefined,
  unit: string
) {
  if (value == null) return '—';
  if (isResCm(def, unit)) {
    const cm = SL.vtlCm(value);
    return cm == null ? '—' : cm.toFixed(1);
  }
  return String(L.roundStep(value, def.round));
}
const DISPERSION = { key: 'formant_dispersion', unit: 'Hz', round: 10 } as GaugeDefinition;
/** A dispersion value as text with its unit: Hz to the nearest 10, or VTL cm to one decimal. */
export function resonanceText(hz: number, unit: string) {
  return gaugeNumeralText(DISPERSION, hz, unit) + ' ' + gaugeUnitLabel(DISPERSION, unit);
}
