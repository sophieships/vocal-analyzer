import type { PreferencesSnapshot } from './types';

export const EMBEDDINGS_KEY = 'speaker-embeddings';
export const REFERENCES_KEY = 'speaker-references';

/*
 * Import merge rules. The browser keeps no modification time per field, so data already saved here
 * may be newer than the backup, and an import never replaces it:
 * - Preferences: a field the destination already has keeps its value. The backup fills only absent
 *   display fields, layout surfaces, per-surface display fields and per-metric target overrides.
 * - Speaker vectors: only rows for sessions this import publishes. Vectors for skipped, deleted or
 *   absent sessions are dropped, so an import never brings back data of a deleted recording.
 * - Speaker references: a backup reference is added when no local reference has the same name.
 * - Any other setting (app config, practice records): written only when the key is absent here.
 * - A practice record or speaker reference deleted here has a tombstone and is never imported, from a
 *   backup of any age.
 */
type Preferences = PreferencesSnapshot['value'];
export function mergePreferences(local: Preferences, imported: Preferences): Preferences {
  const value: Preferences = structuredClone(local);
  for (const section of ['display', 'layout', 'target_overrides'] as const) {
    if (imported[section]) Object.assign(value, { [section]: { ...imported[section], ...local[section] } });
  }
  if (imported.surface_display) {
    const surfaces = { ...imported.surface_display, ...local.surface_display };
    for (const surface of Object.keys(surfaces)) surfaces[surface] = { ...imported.surface_display[surface], ...local.surface_display?.[surface] };
    value.surface_display = surfaces;
  }
  return value;
}
export function mergeSetting(key: string, local: unknown, imported: unknown, published: Set<string>): unknown {
  if (key === EMBEDDINGS_KEY) {
    if (local !== undefined && !Array.isArray(local)) return undefined;
    const rows = (local ?? []) as Array<{ session_id: string }>;
    const additions = (imported as Array<{ session_id: string }>)
      .filter(row => published.has(row.session_id) && !rows.some(existing => existing.session_id === row.session_id));
    return additions.length ? [...rows, ...additions] : undefined;
  }
  if (local === undefined) return imported;
  if (key === REFERENCES_KEY && Array.isArray(local) && Array.isArray(imported)) {
    const names = new Set(local.map(row => row?.name));
    const additions = imported.filter(row => typeof row?.name === 'string' && !names.has(row.name));
    return additions.length ? [...local, ...additions] : undefined;
  }
  return undefined;
}

type Row = Record<string, unknown>;

/** The backup's speaker vectors for the sessions in `added` that this device has no vector for. */
export function addedEmbeddings(local: unknown, backup: unknown, added: Set<string>): Row[] {
  if ((local !== undefined && !Array.isArray(local)) || !Array.isArray(backup)) return [];
  const rows = (local ?? []) as Row[];
  return (backup as Row[]).filter(row => added.has(row?.session_id as string) && !rows.some(existing => existing.session_id === row.session_id));
}

/** The backup's speaker references whose names no local reference has. */
export function addedReferences(local: unknown, backup: unknown[]): Array<Row & { name: string }> {
  if (local !== undefined && !Array.isArray(local)) return [];
  const names = new Set(((local ?? []) as Row[]).map(row => row?.name));
  return (backup as Row[]).filter((row): row is Row & { name: string } => typeof row?.name === 'string' && !names.has(row.name));
}
