import { ApplicationError, validateSettings } from '../application/contracts';
import type { AnalysisSettings, Contracts } from '../application/contracts';

export interface AnalysisProvenance {
  settings: AnalysisSettings;
  config: Record<string, unknown>;
  profile: Record<string, unknown>;
  runtime: { id: string; version: string };
  models: Array<{ id: string; version: string; sha256: string }>;
}
export interface StoredSession {
  session: Contracts['Session'];
  audioId: string | null;
  audioType: string | null;
  provenance: AnalysisProvenance;
}
export interface StoredJob {
  job: Contracts['Job'];
  audioId: string;
  audioType: string;
  provenance: AnalysisProvenance;
  generation: number;
  owner: string | null;
  leaseUntil: number;
  sessionId: string;
}
export interface PreferencesSnapshot {
  revision: number;
  value: Contracts['Preferences'];
}
export interface ModelArtifact {
  id: string;
  version: string;
  sha256: string;
  blobId: string;
  byteLength: number;
  mediaType: string;
}
/**
 * Keys in the `tombstones` store. A session tombstone is keyed by the bare session id; other deleted
 * items use array keys, which never equal a string key. A speaker reference is identified by its name
 * and enrollment time, so a later enrollment under the same name is a different item.
 */
export const tombstoneKey = {
  practiceRecord: (id: string): IDBValidKey => ['practice-record', id],
  speakerReference: (row: { name: string; created_at?: unknown }): IDBValidKey =>
    ['speaker-reference', row.name, typeof row.created_at === 'string' ? row.created_at : ''],
};
export interface StoreChange { kind: 'sessions' | 'jobs' | 'preferences' | 'settings' | 'models'; id?: string }

export function validateProvenance(value: unknown): AnalysisProvenance {
  if (!value || typeof value !== 'object' || Array.isArray(value)) invalid();
  const p = value as AnalysisProvenance;
  validateSettings(p.settings);
  if (!p.config || typeof p.config !== 'object' || Array.isArray(p.config)
    || !p.profile || typeof p.profile !== 'object' || Array.isArray(p.profile)
    || !p.runtime || typeof p.runtime.id !== 'string' || !p.runtime.id
    || typeof p.runtime.version !== 'string' || !p.runtime.version || !Array.isArray(p.models)) invalid();
  for (const model of p.models) {
    if (!model || typeof model.id !== 'string' || typeof model.version !== 'string'
      || typeof model.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(model.sha256)) invalid();
  }
  return structuredClone(p);
}
function invalid(): never { throw new ApplicationError('PROVENANCE_INVALID', 'Saved analysis provenance is incomplete.'); }
