import * as L from '../practice-logic';
import * as SL from '../settings-logic';
import type { GaugeDefinition } from './types';

// Resonance reads out in formant dispersion Hz, the canonical metric, or in vocal tract
// length cm, a derived display unit (never a 0–100 score) chosen in Settings. Only the
// presentation changes; the gauge axis stays in Hz. The spoken live-region readout shares
// these so it cannot drift from the visible numeral and unit.
function isResCm(def: GaugeDefinition, unit: string) {
  return def.key === "formant_dispersion" && unit === "vtl_cm";
}
export function gaugeUnitLabel(def: GaugeDefinition, unit: string) {
  return isResCm(def, unit) ? "cm" : def.unit;
}
/** The gauge's big readout: dispersion Hz rounded to the def's step, or VTL cm to one decimal; "—" without a value. */
export function gaugeNumeralText(def: GaugeDefinition, value: number | null | undefined, unit: string) {
  if (value == null) return "—";
  if (isResCm(def, unit)) {
    var cm = SL.vtlCm(value);
    return cm == null ? "—" : cm.toFixed(1);
  }
  return String(L.roundStep(value, def.round));
}
/** A dispersion value as text with its unit: Hz to the nearest 10, or VTL cm to one decimal. */
export function resonanceText(hz: number, unit: string) {
  const def = { key: "formant_dispersion", unit: "Hz", round: 10 } as GaugeDefinition;
  return gaugeNumeralText(def, hz, unit) + " " + gaugeUnitLabel(def, unit);
}
/** The resonance target band as text. vtl_cm inverts the axis, so the endpoints swap to keep low ≤ high. */
export function resBandText(band: L.Band, unit: string) {
  if (unit === "vtl_cm") {
    var b = SL.resonanceBand({ low: band.low, high: band.high }, "vtl_cm");
    return b ? b.low.toFixed(1) + "–" + b.high.toFixed(1) + " cm" : "Not targeted";
  }
  return Math.round(band.low) + "–" + Math.round(band.high) + " Hz";
}
