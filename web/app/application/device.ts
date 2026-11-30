import { ApplicationError } from './contracts';
import type { BrowserStore } from '../storage/store';
import { storageUsage, type StorageUsage } from '../storage/blobs';
import { restoreArchive, undoRestore, type RestoreUndo } from '../storage/restore';
import type { RestoreSummary } from '../storage/restore-plan';
import type { InstallProgress, PackageInstaller } from '../packages/installer';
import { heldRecapLock } from '../shared/web-locks';
import { audioDurationSeconds } from './audio-length';
import type { BrowserSpeakerInference, SpeakerCapability } from '../inference/speaker';

/** A live take that was stopped and stored, held for the user's Save or Discard, whose recap is gone. */
export interface HeldTake {
  id: string;
  startedAt: string | null;
  label: string | null;
  durationSeconds: number | null;
  /** The practice record the take was recorded for, which also names its Practice take log. */
  recordId: string | null;
}

// Without Web Locks a held take counts as abandoned once its recap has had this long.
const UNLOCKED_HOLD_MS = 10 * 60_000;

/** The speaker-similarity model package a release publishes, as release.json names it. */
export interface SpeakerPackageRelease {
  packageId: string;
  manifestUrl: string;
  manifestSha256: string;
  /** The sum of the package's asset sizes. */
  downloadBytes: number;
}

export interface RuntimeRelease {
  runtimeId: string;
  runtimeManifestUrl: string;
  runtimeManifestSha256: string;
  /** Bytes the browser receives for each runtime file, compressed as the host sends it (web/deploy/assemble.mjs). */
  runtimeTransferBytes: Readonly<Record<string, number>>;
  noticesUrl: string;
  sourcesUrl: string;
  /** Absent when the release publishes no speaker package this application can use. */
  speakerPackage?: SpeakerPackageRelease;
}

/**
 * Storage, backup and package operations that exist only in the browser build, where this
 * browser holds every recording. The native server manages its own storage.
 */
export interface DeviceOperations {
  release: RuntimeRelease;
  packages: PackageInstaller;
  /** Reports the analysis runtime download that the first analysis or report starts; returns an unsubscribe function. */
  watchRuntimeDownload(listener: (progress: InstallProgress) => void): () => void;
  /** Downloads and verifies this release's runtime, resuming an unfinished download; reports through `watchRuntimeDownload`. */
  downloadRuntime(): Promise<void>;
  /**
   * Bytes the first analysis or report would transfer for this release's runtime: 0 once it is
   * installed, or when every file it lacks can be copied from another stored package.
   */
  runtimeDownloadSize(): Promise<number>;
  /** True when this release's runtime is installed; reads only local storage. */
  runtimeInstalled(): Promise<boolean>;
  /**
   * True when another release's runtime finished installing on this device, so the visitor agreed
   * to the analyzer download before and this release's runtime is an update; reads only local storage.
   */
  earlierRuntimeStored(): Promise<boolean>;
  /** Whether new analyses can use the speaker model, and why not. */
  speakerCapability(): Promise<SpeakerCapability>;
  /** Removes the speaker model package once its running inferences have stopped; saved results and references stay. */
  removeSpeakerModel(): Promise<void>;
  /** Calls `listener` when saved sessions change in this tab or another tab; returns an unsubscribe function. */
  watchSessions(listener: () => void): () => void;
  /** Calls `listener` when the set of failed analyses changes in this tab or another tab; returns an unsubscribe function. */
  watchFailedJobs(listener: () => void): () => void;
  usage(requestPersistence?: boolean): Promise<StorageUsage>;
  exportBackup(): Promise<Blob>;
  /**
   * Restores a backup (storage/restore.ts): adds the recordings, practice records and speaker
   * references this device lacks, skips the rest, and replaces the preference sections and settings the
   * backup carries. With `dryRun` it only answers what a restore would do.
   */
  restoreBackup(file: Blob, options?: { dryRun?: boolean }): Promise<RestoreSummary>;
  /** Undoes the last restore; a preference section or setting changed since is kept and named in `kept`. */
  undoRestore(): Promise<RestoreUndo>;
  unindexedFiles(): string[];
  readUnindexedFile(id: string): Promise<Blob>;
  removeUnindexedFiles(ids: string[]): Promise<void>;
  /** Held takes that no open Practice recap holds, so nothing else offers them. */
  heldTakes(): Promise<HeldTake[]>;
}

export function createDeviceOperations(options: {
  store: BrowserStore;
  packages: PackageInstaller;
  release: RuntimeRelease;
  watchRuntimeDownload: DeviceOperations['watchRuntimeDownload'];
  downloadRuntime: DeviceOperations['downloadRuntime'];
  speaker: Pick<BrowserSpeakerInference, 'capability' | 'remove'>;
  /** The default is `navigator.locks` when the browser has it. */
  locks?: LockManager | null;
  now?: () => number;
}): DeviceOperations {
  const { store } = options;
  const locks = options.locks === undefined ? (globalThis.navigator?.locks ?? null) : options.locks;
  const now = options.now ?? Date.now;
  // Null when the jobs could not be read; the next change reads them again.
  const failedJobIds = () =>
    store.listJobs().then(
      (jobs) =>
        jobs
          .filter((job) => job.status === 'error')
          .map((job) => job.id)
          .sort()
          .join('\n'),
      (error) => {
        console.error('Failed analyses could not be checked.', error);
        return null;
      }
    );
  return {
    release: options.release,
    packages: options.packages,
    watchRuntimeDownload: options.watchRuntimeDownload,
    downloadRuntime: options.downloadRuntime,
    runtimeDownloadSize: () =>
      options.packages.downloadSize(options.release.runtimeManifestUrl, {
        packageId: options.release.runtimeId,
        expectedManifestSha256: options.release.runtimeManifestSha256,
        transferBytes: options.release.runtimeTransferBytes,
      }),
    runtimeInstalled: () =>
      options.packages.installed({
        packageId: options.release.runtimeId,
        expectedManifestSha256: options.release.runtimeManifestSha256,
      }),
    earlierRuntimeStored: () => options.packages.storesOtherRuntime(options.release.runtimeId),
    speakerCapability: () => options.speaker.capability(),
    removeSpeakerModel: () => options.speaker.remove(),
    watchSessions: (listener) =>
      store.subscribe((change) => {
        if (change.kind === 'sessions') listener();
      }),
    watchFailedJobs(listener) {
      // Progress updates also change jobs; reading the failed set once they settle keeps them from reloading the library.
      let known = failedJobIds();
      let timer: ReturnType<typeof setTimeout> | undefined;
      const unsubscribe = store.subscribe((change) => {
        if (change.kind !== 'jobs') return;
        clearTimeout(timer);
        timer = setTimeout(() => {
          known = known.then(async (before) => {
            const after = await failedJobIds();
            if (before !== null && after !== null && before !== after) listener();
            return after;
          });
        }, 250);
      });
      return () => {
        clearTimeout(timer);
        unsubscribe();
      };
    },
    usage: storageUsage,
    exportBackup: () => store.exportArchive(),
    restoreBackup: (file, options = {}) =>
      restoreArchive(store, file, { dryRun: options.dryRun, duplicates: 'skip' }),
    undoRestore: () => undoRestore(store),
    unindexedFiles: () => [...store.unindexedFiles],
    async readUnindexedFile(id) {
      if (!store.unindexedFiles.includes(id))
        throw new ApplicationError(
          'NOT_FOUND',
          'This file now belongs to a saved recording or was deleted.'
        );
      return store.blobs.get(id);
    },
    removeUnindexedFiles: (ids) => store.removeUnindexedFiles(ids),
    async heldTakes() {
      const held = locks
        ? new Set(((await locks.query()).held ?? []).map((lock) => lock.name))
        : null;
      const jobs = (await store.listJobs()).filter(
        (job) =>
          job.status === 'held' &&
          (held
            ? !held.has(heldRecapLock(job.id))
            : now() - Date.parse(job.created_at ?? '') > UNLOCKED_HOLD_MS)
      );
      return Promise.all(
        jobs.map(async (job) => ({
          id: job.id,
          startedAt: job.created_at ?? null,
          label: job.label ?? null,
          recordId: typeof job.input?.record_id === 'string' ? job.input.record_id : null,
          // A recording that cannot be read is still offered, without its length, so it can be discarded.
          durationSeconds: await store
            .jobAudio(job.id)
            .then(audioDurationSeconds)
            .catch(() => null),
        }))
      );
    },
  };
}
