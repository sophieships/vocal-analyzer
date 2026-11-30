// The sentences on Settings' Summary rows (SETTINGS.md "Phone hierarchy"): each names a
// section's current values in plain words, for the row that opens it on a phone.
import { formatBytes } from './packages/device-logic';
import type { AnalysisDefaults } from './settings-analysis-defaults';

/** "Resonance in Hz." */
export function displaySummary(resonanceUnit: string): string {
  return 'Resonance in ' + (resonanceUnit === 'vtl_cm' ? 'cm' : 'Hz') + '.';
}

/** "Standard for new recordings." or the values that differ from a fresh install's. */
export function analysisSummary(
  current: AnalysisDefaults,
  fresh: AnalysisDefaults,
  label: (key: 'formant_mode' | 'sibilant_method') => string
): string {
  const parts: string[] = [];
  if (current.pitch_floor !== fresh.pitch_floor || current.pitch_ceiling !== fresh.pitch_ceiling) {
    parts.push('Pitch range ' + current.pitch_floor + '–' + current.pitch_ceiling + ' Hz.');
  }
  if (current.formant_mode !== fresh.formant_mode)
    parts.push('Formant mode ' + label('formant_mode') + '.');
  if (current.sibilant_method !== fresh.sibilant_method)
    parts.push('Sibilant analysis ' + label('sibilant_method') + '.');
  return parts.length ? parts.join(' ') : 'Standard for new recordings.';
}

const PROTECTION: Record<string, string> = {
  persistent: 'Persistent.',
  'best-effort': 'Not persistent yet.',
  denied: 'Not persistent, so export a backup regularly.',
  unavailable: 'This browser cannot keep storage persistent.',
};

/** "204 MB used. Not persistent yet." */
export function storageSummary(
  usage: { usage: number | null; persistence: string } | null,
  strayFiles: number
): string {
  if (!usage) return 'Checking storage use…';
  const used = usage.usage === null ? '' : formatBytes(usage.usage) + ' used. ';
  const stray = strayFiles
    ? ' ' + strayFiles + ' stored file' + (strayFiles === 1 ? '' : 's') + ' without an entry.'
    : '';
  return used + (PROTECTION[usage.persistence] || PROTECTION['best-effort']) + stray;
}

/** The runtime's unpacked size, null when it is not downloaded, or 'damaged'; undefined before it is read. */
export function runtimeSummary(
  runtime: number | null | 'damaged' | undefined,
  online: boolean
): string {
  const waits = online ? '' : ' Downloads wait for a connection.';
  if (runtime === undefined) return 'Checking the downloads…';
  if (runtime === 'damaged')
    return 'Damaged; it downloads again the next time you analyze.' + waits;
  if (runtime === null)
    return 'Not downloaded yet; it downloads the first time you analyze.' + waits;
  return 'Downloaded, ' + formatBytes(runtime) + ' on this device.';
}

/** Whether this device holds a key, and whether the server asks for one (null when unknown). */
export function remoteSummary(keySaved: boolean, required: boolean | null): string {
  if (required === false)
    return keySaved
      ? 'This server needs no key; one is saved on this device.'
      : 'This server needs no key.';
  if (keySaved) return 'Access key saved on this device.';
  return required
    ? 'This server needs a key; none is saved on this device.'
    : 'No access key on this device.';
}

/** "Practice shows your own choice of gauges." when Practice has a saved layout; empty is the standard one. */
export function layoutSummary(layout: Record<string, unknown[] | undefined> | undefined): string {
  return layout?.practice?.length
    ? 'Practice shows your own choice of gauges.'
    : 'Practice shows the standard gauges.';
}
