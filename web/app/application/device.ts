import { ApplicationError } from './contracts';
import type { BrowserStore } from '../storage/store';
import { storageUsage, type StorageUsage } from '../storage/blobs';
import type { InstallProgress, PackageInstaller } from '../packages/installer';
import type { TakeRecovery } from '../worker/live-capture';

export interface RuntimeRelease {
  runtimeId: string;
  runtimeManifestUrl: string;
  runtimeManifestSha256: string;
  noticesUrl: string;
  sourcesUrl: string;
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
  /** Bytes the first analysis or report would download for this release's runtime; 0 once it is installed. */
  runtimeDownloadSize(): Promise<number>;
  /** Calls `listener` when saved sessions change in this tab or another tab; returns an unsubscribe function. */
  watchSessions(listener: () => void): () => void;
  usage(requestPersistence?: boolean): Promise<StorageUsage>;
  exportBackup(): Promise<Blob>;
  /** Adds recordings that are not on this device; recordings already here or deleted here are skipped. */
  importBackup(file: Blob): Promise<{ imported: number; skipped: number }>;
  unindexedFiles(): string[];
  readUnindexedFile(id: string): Promise<Blob>;
  removeUnindexedFiles(ids: string[]): Promise<void>;
  /** Live takes whose tab closed before they were saved. */
  takes: TakeRecovery;
}

export function createDeviceOperations(options: {
  store: BrowserStore;
  packages: PackageInstaller;
  release: RuntimeRelease;
  watchRuntimeDownload: DeviceOperations['watchRuntimeDownload'];
  takes: TakeRecovery;
}): DeviceOperations {
  const { store } = options;
  return {
    release: options.release,
    packages: options.packages,
    watchRuntimeDownload: options.watchRuntimeDownload,
    runtimeDownloadSize: () => options.packages.downloadSize(options.release.runtimeManifestUrl, {
      packageId: options.release.runtimeId, expectedManifestSha256: options.release.runtimeManifestSha256,
    }),
    watchSessions: listener => store.subscribe(change => { if (change.kind === 'sessions') listener(); }),
    usage: storageUsage,
    exportBackup: () => store.exportArchive(),
    importBackup: file => store.importArchive(file, { duplicates: 'skip' }),
    unindexedFiles: () => [...store.unindexedFiles],
    async readUnindexedFile(id) {
      if (!store.unindexedFiles.includes(id)) throw new ApplicationError('NOT_FOUND', 'This file now belongs to a saved recording or was deleted.');
      return store.blobs.get(id);
    },
    removeUnindexedFiles: ids => store.removeUnindexedFiles(ids),
    takes: options.takes,
  };
}
