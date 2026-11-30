export const EMBEDDINGS_KEY = 'speaker-embeddings';
export const REFERENCES_KEY = 'speaker-references';

export function hasEmbeddingSession(row: unknown): row is { session_id: string } {
  return (
    row !== null &&
    typeof row === 'object' &&
    'session_id' in row &&
    typeof row.session_id === 'string'
  );
}

/*
 * The record rules of a restore (restore.ts):
 * - Speaker vectors: only rows for sessions the restore adds. Vectors for skipped, deleted or absent
 *   sessions are dropped, so a restore never brings back data of a deleted recording.
 * - Speaker references: a backup reference is added when no local reference has the same name.
 * - A practice record or speaker reference deleted here has a tombstone and is never restored, from a
 *   backup of any age (restore.ts reads the tombstones).
 */
type Row = Record<string, unknown>;

/** The backup's speaker vectors for the sessions in `added` that this device has no vector for. */
export function addedEmbeddings(local: unknown, backup: unknown, added: Set<string>): Row[] {
  if ((local !== undefined && !Array.isArray(local)) || !Array.isArray(backup)) return [];
  const rows = (local ?? []) as Row[];
  return (backup as Row[]).filter(
    (row) =>
      added.has(row?.session_id as string) &&
      !rows.some((existing) => existing.session_id === row.session_id)
  );
}

/** The backup's speaker references whose names no local reference has. */
export function addedReferences(local: unknown, backup: unknown[]): Array<Row & { name: string }> {
  if (local !== undefined && !Array.isArray(local)) return [];
  const names = new Set(((local ?? []) as Row[]).map((row) => row?.name));
  return (backup as Row[]).filter(
    (row): row is Row & { name: string } => typeof row?.name === 'string' && !names.has(row.name)
  );
}
