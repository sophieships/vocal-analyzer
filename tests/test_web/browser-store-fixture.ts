import assert from 'node:assert/strict';
import { IDBFactory } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { restoreArchive } from '../../web/app/storage/restore';
import type { ArchivedSession, Manifest } from '../../web/app/storage/archive-format';
import type { BrowserStore } from '../../web/app/storage/types';
import type { BlobRepository } from '../../web/app/storage/blobs';
import type { AnalysisProvenance } from '../../web/app/storage/types';
import { validate, type Contracts } from '../../web/app/application/contracts';
import { sha256 } from '../../web/app/storage/blobs';
import catalogs from '../../web/app/application/catalog.json';

export class MemoryBlobs implements BlobRepository {
  files = new Map<string, Blob>();
  quota = Infinity;
  async put(id: string, blob: Blob) {
    if (blob.size > this.quota) throw new DOMException('Full', 'QuotaExceededError');
    this.files.set(id, new Blob([blob]));
  }
  async get(id: string) {
    return this.files.get(id) ?? Promise.reject(new DOMException('Missing', 'NotFoundError'));
  }
  async remove(id: string) {
    this.files.delete(id);
  }
  async keys() {
    return [...this.files.keys()];
  }
}

export async function setup() {
  const blobs = new MemoryBlobs();
  const indexedDB = new IDBFactory();
  let now = 1000;
  const options = { indexedDB, blobs, channel: null, locks: memoryLocks(), now: () => now };
  const store = await openBrowserStore(options);
  return {
    store,
    blobs,
    options,
    advance: (delta: number) => {
      now += delta;
    },
  };
}

// Exported and legacy wire shapes, editable before the import validates them.
type ArchiveManifest = Omit<Manifest, 'version' | 'preferences' | 'sessions'> & {
  version: number;
  preferences: Record<string, unknown>;
  sessions: (Omit<ArchivedSession, 'resultId' | 'session'> & {
    resultId?: ArchivedSession['resultId'];
    session: ArchivedSession['session'] & Partial<Pick<Contracts['Session'], 'result'>>;
  })[];
};

async function manifestOf(blob: Blob): Promise<{ manifest: ArchiveManifest; end: number }> {
  const size = new DataView(await blob.slice(8, 12).arrayBuffer()).getUint32(0, false);
  const envelope = JSON.parse(await blob.slice(12, 12 + size).text()) as { body: string };
  return { manifest: JSON.parse(envelope.body) as ArchiveManifest, end: 12 + size };
}

async function archiveOf(body: string, artifacts: Blob[]): Promise<Blob> {
  const next = new Blob([JSON.stringify({ body, sha256: await sha256(new Blob([body])) })]);
  const length = new Uint8Array(4);
  new DataView(length.buffer).setUint32(0, next.size, false);
  return new Blob(['VABAK001', length, next, ...artifacts]);
}

/** Restores `blob` into `store` and counts the recordings it added and skipped: sessions and unfinished analyses together. */
export async function restoredRecordings(
  store: BrowserStore,
  blob: Blob,
  options?: { duplicates?: 'error' | 'skip' }
) {
  const { added, skipped } = await restoreArchive(store, blob, options);
  return {
    added: added.sessions + added.unfinished_analyses,
    skipped: skipped.sessions + skipped.unfinished_analyses,
  };
}

export async function rewriteArchive(
  blob: Blob,
  change: (manifest: ArchiveManifest) => void,
  encode: (manifest: ArchiveManifest) => string = JSON.stringify
): Promise<Blob> {
  const { manifest, end } = await manifestOf(blob);
  change(manifest);
  return archiveOf(encode(manifest), [blob.slice(end)]);
}

/** A version-4 backup written the way version 3 wrote it: each report inline in its session row. */
export async function asVersion3(blob: Blob): Promise<Blob> {
  const { manifest, end } = await manifestOf(blob);
  const reports = new Map<string, Blob>();
  const recordings: Blob[] = [];
  let offset = end;
  manifest.artifacts = manifest.artifacts.filter((artifact) => {
    const bytes = blob.slice(offset, (offset += artifact.byteLength));
    if (artifact.mediaType !== 'application/json') recordings.push(bytes);
    else reports.set(artifact.id, bytes);
    return artifact.mediaType !== 'application/json';
  });
  for (const row of manifest.sessions) {
    const result = row.resultId ? reports.get(row.resultId) : undefined;
    assert.ok(result);
    row.session.result = JSON.parse(await result.text()) as Contracts['Session']['result'];
    delete row.resultId;
  }
  manifest.version = 3;
  return archiveOf(JSON.stringify(manifest), recordings);
}

export const provenance: AnalysisProvenance = {
  settings: {},
  config: { goal_profile: 'feminine' },
  profile: { key: 'feminine' },
  runtime: { id: 'praat', version: '1' },
  models: [],
};
// A job's provenance carries the config and preferences a retry analyzes with.
export const jobProvenance: AnalysisProvenance = {
  ...provenance,
  config: catalogs.config,
  profile: { key: 'feminine', preferences: { schema_version: 2 } },
};
export const report = validate('AnalysisReport', {
  analysis: {
    audio_info: {
      duration_seconds: 1,
      sample_rate: 16000,
      num_channels: 1,
      file_path: 'voice.wav',
    },
    pitch: {
      mean: 200,
      median: 200,
      min: 180,
      max: 220,
      std_dev: 10,
      range: 40,
      percentage_voiced: 1,
    },
    formants: {},
    harmonicity: { mean_hnr_db: null },
    spectral_tilt: null,
  },
  timeline: {
    duration: 1,
    pitch_contour: [[0, null]],
    formant_tracks: [],
    intensity_contour: [],
    waveform_samples: [],
    waveform_sample_rate: 4000,
  },
  metrics: [],
});
export const session = (id: string) => ({
  id,
  filename: 'voice.wav',
  label: null,
  timestamp: '2026-09-22T00:00:00Z',
  has_audio: true,
  result: report,
});
export async function saved(
  store: Awaited<ReturnType<typeof openBrowserStore>>,
  id = 'one',
  fields: Pick<Contracts['Job'], 'input'> = {}
) {
  await store.createJob(
    { id, status: 'queued', ...fields },
    new Blob(['recording'], { type: 'audio/wav' }),
    provenance
  );
  const claim = await store.claimJob(id, 'tab-a');
  assert.ok(claim);
  assert.equal(await store.completeJob(id, claim.generation, 'tab-a', session(id)), true);
}

export const pitchBand = async (store: Awaited<ReturnType<typeof setup>>['store']) =>
  (await store.getPreferences()).value.target_overrides?.pitch;
