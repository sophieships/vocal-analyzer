// The sentences on Settings' Summary rows (SETTINGS.md "Phone hierarchy"): each names a
// section's current values in plain words, for the row that opens it on a phone.
import { formatBytes } from './packages/device-logic';
import type { AnalysisDefaults } from './settings-analysis-defaults';

type Mode = 'inherit' | 'on' | 'off';
const PAGE_NAMES: Record<string, string> = { home: 'Home', studio: 'Studio', practice: 'Practice' };

/** "A, B and C". */
function list(names: string[]): string {
  return names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
}

/** "Gender coding on, except in Studio. Resonance in Hz." */
export function displaySummary(coding: boolean, pages: Record<string, Mode>, resonanceUnit: string): string {
  const differs = Object.keys(pages).filter(page => pages[page] !== 'inherit' && (pages[page] === 'on') !== coding);
  const except = differs.length ? ', except in ' + list(differs.map(page => PAGE_NAMES[page] || page)) : '';
  return 'Gender coding ' + (coding ? 'on' : 'off') + except + '. Resonance in ' + (resonanceUnit === 'vtl_cm' ? 'cm' : 'Hz') + '.';
}

/** "Standard for new recordings." or the values that differ from a fresh install's. */
export function analysisSummary(current: AnalysisDefaults, fresh: AnalysisDefaults, label: (key: 'formant_mode' | 'sibilant_method') => string): string {
  const parts: string[] = [];
  if (current.pitch_floor !== fresh.pitch_floor || current.pitch_ceiling !== fresh.pitch_ceiling) {
    parts.push('Pitch range ' + current.pitch_floor + '–' + current.pitch_ceiling + ' Hz.');
  }
  if (current.formant_mode !== fresh.formant_mode) parts.push('Formant mode ' + label('formant_mode') + '.');
  if (current.sibilant_method !== fresh.sibilant_method) parts.push('Sibilant analysis ' + label('sibilant_method') + '.');
  return parts.length ? parts.join(' ') : 'Standard for new recordings.';
}

const PROTECTION: Record<string, string> = {
  persistent: 'Protected from clean-up.',
  'best-effort': 'Not yet protected from clean-up.',
  denied: 'Not protected from clean-up, so export a backup regularly.',
  unavailable: 'This browser cannot protect it from clean-up.',
};

/** "204 MB used. Not yet protected from clean-up." */
export function storageSummary(usage: { usage: number | null; persistence: string } | null, strayFiles: number): string {
  if (!usage) return 'Checking storage use…';
  const used = usage.usage === null ? '' : formatBytes(usage.usage) + ' used. ';
  const stray = strayFiles ? ' ' + strayFiles + ' stored file' + (strayFiles === 1 ? '' : 's') + ' without an entry.' : '';
  return used + (PROTECTION[usage.persistence] || PROTECTION['best-effort']) + stray;
}

/** The runtime's unpacked size, null when it is not downloaded, or 'damaged'; undefined before it is read. */
export function runtimeSummary(runtime: number | null | 'damaged' | undefined, online: boolean): string {
  const waits = online ? '' : ' Downloads wait for a connection.';
  if (runtime === undefined) return 'Checking the downloaded packages…';
  if (runtime === 'damaged') return 'Damaged; it downloads again the next time you analyze.' + waits;
  if (runtime === null) return 'Not downloaded yet; it downloads the first time you analyze.' + waits;
  return 'Downloaded, ' + formatBytes(runtime) + ' on this device.';
}

/** Whether this device holds a key, and whether the server asks for one (null when unknown). */
export function remoteSummary(keySaved: boolean, required: boolean | null): string {
  if (required === false) return keySaved ? 'This server needs no key; one is saved on this device.' : 'This server needs no key.';
  if (keySaved) return 'Access key saved on this device.';
  return required ? 'This server needs a key; none is saved on this device.' : 'No access key on this device.';
}

/** "Home and Practice use your own order." from the saved layouts, where empty is the standard one. */
export function layoutSummary(layout: Record<string, unknown[] | undefined> | undefined): string {
  const own = Object.keys(PAGE_NAMES).filter(page => (layout?.[page]?.length ?? 0) > 0);
  if (!own.length) return 'Every page uses its standard layout.';
  return list(own.map(page => PAGE_NAMES[page])) + (own.length === 1 ? ' uses' : ' use') + ' your own order.';
}
