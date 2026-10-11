import type { Contracts } from '../application/contracts';
import type { StudioReport } from './types';
import { byKey, fmtBand, fmtHz } from './studio-logic';
import { resonanceBand, resonanceReading, resonanceUnitLabel } from '../settings-logic';
/*
 * Pure model for Studio's "Hear it" panel (sketch-panel.ts renders it): which
 * synthetic sketches can play, the measured-versus-target rows, and the
 * synthesis request for each side.
 */

export type SketchSide = 'take' | 'target';
export type SketchParams = Contracts['SketchView']['params'];
export type SketchRowKey = 'f0' | 'resonance' | 'f1' | 'f2' | 'f3' | 'tilt' | 'oq';
export interface SketchRow { key: SketchRowKey; label: string; take: string; target: string }
export interface SketchPanelModel {
  available: boolean;
  sides: SketchSide[];
  rows: SketchRow[];
  requests: Partial<Record<SketchSide, Contracts['SketchRequest']>>;
}
export interface SketchPanelInput {
  result: StudioReport;
  /** The saved session the take sketch is synthesized from. */
  sessionId: string | null;
  /** Whether this install has the klattwerk synthesizer (capabilities.synthesis.klattwerk). */
  klattwerk: boolean;
  resonanceUnit: string;
  /**
   * What each side's synthesis returned: its parameters, or null when the
   * server could not sketch that side. A side not synthesized yet is absent.
   */
  sketches: Partial<Record<SketchSide, SketchParams | null>>;
}

export const SKETCH_SIDES: { side: SketchSide; label: string }[] = [
  { side: 'take', label: 'This take' },
  { side: 'target', label: 'Target' },
];
const NONE = '—';
const FORMANT_ROWS: { key: SketchRowKey; metric: string; index: number }[] = [
  { key: 'f1', metric: 'f1_median', index: 0 },
  { key: 'f2', metric: 'f2_median', index: 1 },
  { key: 'f3', metric: 'f3_median', index: 2 },
];

function measured(result: StudioReport, key: string): number | null {
  const value = byKey(result.metrics, key)?.value;
  return typeof value === 'number' && value > 0 ? value : null;
}

function resonanceText(value: number | null, unit: string) {
  const reading = resonanceReading(value, unit);
  return reading.value == null ? NONE : reading.value.toFixed(reading.digits) + ' ' + reading.unit;
}

function resonanceBandText(band: { low: number; high: number } | null | undefined, unit: string) {
  const shown = resonanceBand(band, unit);
  if (!shown) return NONE;
  const digits = unit === 'vtl_cm' ? 1 : 0;
  return shown.low.toFixed(digits) + '–' + shown.high.toFixed(digits) + ' ' + resonanceUnitLabel(unit);
}

export function sketchPanelModel(input: SketchPanelInput): SketchPanelModel {
  const { result, sessionId, klattwerk, resonanceUnit: unit, sketches } = input;
  const targets = result.targets || {};
  const f0 = measured(result, 'f0');
  const formants = FORMANT_ROWS.map((row) => measured(result, row.metric));
  const requests: SketchPanelModel['requests'] = {};
  if (sessionId && f0 != null && formants.every((v) => v != null) && sketches.take !== null) {
    requests.take = { kind: 'take', session_id: sessionId };
  }
  if (targets.pitch && targets.resonance && sketches.target !== null) {
    requests.target = { kind: 'target' };
  }
  const sides = klattwerk ? SKETCH_SIDES.map((s) => s.side).filter((side) => requests[side]) : [];
  const take = sketches.take || null;
  const target = sketches.target || null;
  const rows: SketchRow[] = [
    {
      key: 'f0', label: 'Pitch (F0)',
      take: f0 == null ? NONE : fmtHz(f0),
      target: targets.pitch ? fmtBand(targets.pitch) : NONE,
    },
    {
      key: 'resonance', label: unit === 'vtl_cm' ? 'Vocal tract length' : 'Formant dispersion',
      take: resonanceText(measured(result, 'formant_dispersion'), unit),
      target: resonanceBandText(targets.resonance, unit),
    },
    ...FORMANT_ROWS.map((row, i) => ({
      key: row.key, label: 'F' + (row.index + 1),
      take: formants[i] == null ? NONE : fmtHz(formants[i]!),
      target: target ? fmtHz(target.formants_hz[row.index]) : NONE,
    })),
  ];
  // Tilt and open quotient are synthesis controls, known once a sketch returns.
  if (take || target) {
    rows.push(
      {
        key: 'tilt', label: 'Spectral tilt',
        take: take ? take.tilt_db.toFixed(1) + ' dB' : NONE,
        target: target ? target.tilt_db.toFixed(1) + ' dB' : NONE,
      },
      {
        key: 'oq', label: 'Open quotient',
        take: take ? take.oq.toFixed(2) : NONE,
        target: target ? target.oq.toFixed(2) : NONE,
      },
    );
  }
  return { available: sides.length > 0, sides, rows, requests };
}
