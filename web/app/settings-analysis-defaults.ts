import type { Contracts } from './application/contracts';
import catalog from './application/catalog.json';

// The saved analysis settings that Settings edits; the rest of
// /config analysis_settings is not user-editable here.
export interface AnalysisDefaults {
  pitch_floor: number;
  pitch_ceiling: number;
  formant_mode: NonNullable<Contracts['ConfigUpdate']['formant_mode']>;
  sibilant_method: NonNullable<Contracts['ConfigUpdate']['sibilant_method']>;
}
// A setting that was never saved reads as the value a fresh install analyzes with.
export function analysisDefaults(
  settings: Partial<Contracts['AnalysisSettings']>
): AnalysisDefaults {
  const fresh = catalog.config.analysis_settings;
  // The config never saves per_vowel alone, though AnalysisSettings allows it.
  const formantMode = FORMANT_MODES.find(function (m) {
    return m.value === settings.formant_mode;
  });
  return {
    pitch_floor: settings.pitch_floor ?? fresh.pitch_floor,
    pitch_ceiling: settings.pitch_ceiling ?? fresh.pitch_ceiling,
    formant_mode: formantMode
      ? formantMode.value
      : (fresh.formant_mode as AnalysisDefaults['formant_mode']),
    sibilant_method:
      settings.sibilant_method ?? (fresh.sibilant_method as AnalysisDefaults['sibilant_method']),
  };
}
export const FORMANT_MODES: { value: AnalysisDefaults['formant_mode']; label: string }[] = [
  { value: 'both', label: 'Both' },
  { value: 'whole', label: 'Whole recording' },
];
export const SIBILANT_METHODS: { value: AnalysisDefaults['sibilant_method']; label: string }[] = [
  { value: 'energy', label: 'Energy heuristic' },
  { value: 'word_gated', label: 'Word-gated' },
  { value: 'off', label: 'Off' },
];
