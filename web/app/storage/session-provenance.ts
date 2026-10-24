import { validate } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { effectiveBand } from '../application/targets';
import { validateProvenance } from './types';
import type { StoredSession } from './types';

type Block = NonNullable<Contracts['AnalysisReport']['provenance']>;
type Band = { low: number; high: number };
type Override = { low?: number | null; high?: number | null };

/** A session row as stored before ADR 0004, when a provenance object sat beside the report. */
export type LegacySessionRow = Omit<StoredSession, 'models'> & { models?: unknown; provenance?: unknown };

/**
 * A session row in the current shape, used by the IndexedDB upgrade to version 5 and by the backup
 * importer. A row stored before ADR 0004 kept a provenance object beside its report: when the report
 * has no provenance block, the block is built from that object, and the object's speaker models move
 * to the row's `models`.
 */
export function currentSessionRow(row: LegacySessionRow): StoredSession {
  const { provenance, ...current } = row;
  if (provenance === undefined) return current as StoredSession;
  const report = current.session?.result;
  const block = report && !report.provenance ? legacyBlock(provenance, report) : null;
  const models = (provenance as { models?: unknown } | null)?.models;
  return {
    ...current,
    ...(block ? { session: { ...current.session, result: { ...report, provenance: block } } } : {}),
    models: Array.isArray(models) ? models : [],
  };
}

/**
 * The block for a report stored before reports carried one. Its hashes are the job's, null for a job
 * created before the browser hashed its input; `method_versions` is the report's own map, so a field
 * the engine left at method 1 is absent and reads as "1".
 */
function legacyBlock(provenance: unknown, report: Contracts['AnalysisReport']): Block | null {
  try {
    const old = validateProvenance(provenance);
    const profile = old.profile as { key: string; target_bands: Record<string, Band>; target_directions: Record<string, string>;
      preferences?: { target_overrides?: Record<string, Override> } };
    const overrides = profile.preferences?.target_overrides ?? {};
    const versions = report.analysis.analysis_method_version;
    const block = {
      method_versions: typeof versions === 'object' ? { ...versions } : {},
      analysis_settings: report.analysis_settings,
      input_sha256: old.input_sha256 ?? null,
      stored_sha256: old.stored_sha256 ?? null,
      runtime: { kind: 'browser', runtime_id: old.runtime.id, runtime_manifest_sha256: old.runtime.version, application_sha256: report.runtime_sha256 },
      profile: {
        key: profile.key,
        target_bands: Object.fromEntries(Object.entries(profile.target_bands).map(([metric, band]) => [metric, effectiveBand(band, overrides[metric])])),
        target_directions: { ...profile.target_directions },
        overrides: Object.fromEntries(Object.entries(overrides).map(([metric, bounds]) => [metric, { low: bounds.low ?? null, high: bounds.high ?? null }])),
      },
      ...(old.rerun_of ? { rerun_of: old.rerun_of } : {}),
    };
    return validate('AnalysisReport', { analysis: report.analysis, provenance: block }).provenance ?? null;
  } catch {
    // A damaged row, or a report stored before it carried its application hash (2026-09-23), cannot
    // form a valid block; the report keeps none.
    return null;
  }
}
