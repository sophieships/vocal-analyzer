import { validate } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { effectiveBand } from '../application/targets';
import { readableModels, validateProvenance } from './types';
import type { AnalysisProvenance, StoredSession } from './types';

type Block = NonNullable<Contracts['AnalysisReport']['provenance']>;
type Band = { low: number; high: number };
type Override = { low?: number | null; high?: number | null };

/** A session row as stored before ADR 0004, when a provenance object sat beside the report. */
export type LegacySessionRow = Omit<StoredSession, 'models'> & { models?: unknown };

/**
 * A session row in the current shape, used by the IndexedDB upgrade to version 5 and by backup export
 * and import. A row stored before ADR 0004 kept a provenance object beside its report: when the report
 * has no provenance block, the block is built from that object and the object's speaker models move to
 * the row's `models`. When no block can be built the row keeps the object. An object that fails
 * validation is kept when `malformed` is 'keep' (the upgrade, which must not abort) and rejected with
 * PROVENANCE_INVALID when it is 'reject' (a backup). Malformed `models` read as none.
 */
export function currentSessionRow(
  row: LegacySessionRow,
  malformed: 'keep' | 'reject'
): StoredSession {
  const { provenance, models, ...current } = row;
  if (provenance === undefined) return { ...current, models: readableModels(models) };
  let old: AnalysisProvenance;
  try {
    old = validateProvenance(provenance);
  } catch (error) {
    if (malformed === 'reject') throw error;
    console.warn(`Session ${current.session?.id} keeps provenance this build cannot read.`, error);
    return { ...current, models: readableModels(models), provenance };
  }
  const report = current.session?.result;
  // A report that already carries its block makes the object beside it redundant.
  if (report?.provenance) return { ...current, models: old.models };
  const block = report ? legacyBlock(old, report, current.session.id) : null;
  if (!report || !block) return { ...current, models: old.models, provenance };
  return {
    ...current,
    session: { ...current.session, result: { ...report, provenance: block } },
    models: old.models,
  };
}

/**
 * The block for a report stored before reports carried one. Its hashes are the job's, null for a job
 * created before the browser hashed its input; `method_versions` is the report's own map, so a field
 * the engine left at method 1 is absent and reads as "1" (ADR 0004). A report whose analysis names one
 * version for all its fields gets an entry at that version for every field it holds.
 */
function legacyBlock(
  old: AnalysisProvenance,
  report: Contracts['AnalysisReport'],
  id: string
): Block | null {
  // A report stored before it carried its application hash (2026-09-23) cannot form a block.
  if (!report.runtime_sha256) return null;
  try {
    const profile = old.profile as {
      key: string;
      target_bands: Record<string, Band>;
      target_directions: Record<string, string>;
      preferences?: { target_overrides?: Record<string, Override> };
    };
    const overrides = profile.preferences?.target_overrides ?? {};
    const versions = report.analysis.analysis_method_version;
    const block = {
      method_versions:
        typeof versions === 'string' ? everyField(report.analysis, versions) : { ...versions },
      analysis_settings: report.analysis_settings,
      input_sha256: old.input_sha256 ?? null,
      stored_sha256: old.stored_sha256 ?? null,
      runtime: {
        kind: 'browser',
        runtime_id: old.runtime.id,
        runtime_manifest_sha256: old.runtime.version,
        application_sha256: report.runtime_sha256,
      },
      profile: {
        key: profile.key,
        target_bands: Object.fromEntries(
          Object.entries(profile.target_bands).map(([metric, band]) => [
            metric,
            effectiveBand(band, overrides[metric]),
          ])
        ),
        target_directions: { ...profile.target_directions },
        overrides: Object.fromEntries(
          Object.entries(overrides).map(([metric, bounds]) => [
            metric,
            { low: bounds.low ?? null, high: bounds.high ?? null },
          ])
        ),
      },
      ...(old.rerun_of ? { rerun_of: old.rerun_of } : {}),
    };
    return (
      validate('AnalysisReport', { analysis: report.analysis, provenance: block }).provenance ??
      null
    );
  } catch (error) {
    console.warn(
      `Session ${id} keeps its provenance beside the report: it does not form a valid block.`,
      error
    );
    return null;
  }
}

/**
 * `version` for the dotted path of every field `analysis` holds, the way `engine/method_versions.py`
 * names them: an object's fields by their keys, the fields of objects in a list without an index.
 */
function everyField(
  analysis: Contracts['AnalysisReport']['analysis'],
  version: string
): Record<string, string> {
  const versions: Record<string, string> = {};
  const visit = (value: unknown, path: string): void => {
    const objects = Array.isArray(value)
      ? value.filter((item) => item !== null && typeof item === 'object' && !Array.isArray(item))
      : [value];
    if (
      value === null ||
      typeof value !== 'object' ||
      (Array.isArray(value) && objects.length === 0)
    ) {
      versions[path] = version;
      return;
    }
    for (const item of objects) {
      for (const [key, field] of Object.entries(item as object)) visit(field, `${path}.${key}`);
    }
  };
  for (const [key, field] of Object.entries(analysis)) {
    if (key !== 'analysis_method_version') visit(field, key);
  }
  return versions;
}
