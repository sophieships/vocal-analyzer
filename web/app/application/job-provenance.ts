import { ApplicationError, validate } from './contracts';
import type { AnalysisSettings, Contracts } from './contracts';
import type { AnalysisProvenance } from '../storage/types';
import type { AnalysisTask } from '../worker/scheduler';

/**
 * What a browser job records about its analysis when it is created: the settings, the config, the
 * catalog profile with the preferences it is resolved against, the runtime identity, the models and
 * the input hashes (ADR 0004). The worker builds its task from it.
 */
export function jobProvenance(
  profiles: Contracts['Profiles'],
  settings: AnalysisSettings,
  config: Contracts['AppConfig'],
  preferences: Contracts['Preferences'],
  runtime: AnalysisProvenance['runtime'],
  models: AnalysisProvenance['models'],
  input: InputHashes
): AnalysisProvenance {
  const profile = profiles.profiles.find(
    (profile) => profile.key === (settings.goal_profile ?? config.goal_profile)
  );
  if (!profile) throw new ApplicationError('PROFILE_INVALID', 'Unknown analysis profile.');
  return {
    settings: structuredClone(settings),
    config: { ...config },
    profile: { ...profile, preferences },
    runtime,
    models,
    ...input,
  };
}

/**
 * The worker task for a claimed job, built from the provenance the job saved when it was created.
 * The block names `runtime`, the runtime that runs the job, which differs from the saved one when a
 * held job runs after an update.
 */
export function analysisTask(
  jobId: string,
  claim: { job: Contracts['Job']; generation: number; audio: Blob; provenance: AnalysisProvenance },
  runtime: AnalysisProvenance['runtime']
): AnalysisTask {
  return {
    jobId,
    requestId: crypto.randomUUID(),
    generation: claim.generation,
    file: new File([claim.audio], claim.job.filename ?? 'recording.wav', {
      type: claim.audio.type,
    }),
    settings: claim.provenance.settings,
    config: validate('AppConfig', claim.provenance.config),
    preferences: validate('Preferences', claim.provenance.profile.preferences),
    // A job saved before its input was hashed has no hash fields.
    provenance: {
      input_sha256: claim.provenance.input_sha256 ?? null,
      stored_sha256: claim.provenance.stored_sha256 ?? null,
      rerun_of: claim.provenance.rerun_of ?? null,
      runtime: {
        kind: 'browser',
        runtime_id: runtime.id,
        runtime_manifest_sha256: runtime.version,
      },
    },
  };
}

export type InputHashes = Required<
  Pick<AnalysisProvenance, 'input_sha256' | 'stored_sha256' | 'rerun_of'>
>;

/**
 * Where an analysis's bytes came from. `original` is the file the person chose when the analyzed
 * file is cut from it (the over-length retry); a rerun passes the stored session's `sha256`, which
 * is null for a session saved before the input was hashed, and the session id it reruns.
 */
/** `recordedAt` is the date of the take a rerun re-analyses; the rerun's session keeps it. */
export interface AnalysisSource {
  original?: File;
  sha256?: string | null;
  rerunOf?: string;
  recordedAt?: string;
}

/**
 * The hashes ADR 0004 records: `input_sha256` of the bytes the person gave the app, before any
 * conversion or trim, and `stored_sha256` of the analyzed file when its bytes differ, else null.
 */
export async function inputHashes(
  upload: File,
  analyzed: File,
  source: AnalysisSource,
  sha256: (file: Blob) => Promise<string>
): Promise<InputHashes> {
  const original = source.original ?? upload;
  const input = source.sha256 !== undefined ? source.sha256 : await sha256(original);
  // A rerun of a session saved before its input was hashed records neither hash, as the server does.
  if (input === null)
    return { input_sha256: null, stored_sha256: null, rerun_of: source.rerunOf ?? null };
  const stored =
    analyzed === original && source.sha256 === undefined ? input : await sha256(analyzed);
  return {
    input_sha256: input,
    stored_sha256: stored === input ? null : stored,
    rerun_of: source.rerunOf ?? null,
  };
}
