import type { InstallProgress } from './installer';
import { packageAssets, type PackageManifest } from './manifest';
import type { StorageUsage } from '../storage/blobs';
import type { SpeakerCapability } from '../inference/speaker';
import type { RestoreUndo } from '../storage/restore';
import type { RestoreSummary } from '../storage/restore-plan';

// Copy and arithmetic for the browser-only storage, backup and package controls.
// Sizes use decimal units (1 MB = 1,000,000 bytes), as operating systems report them.

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return 'unknown size';
  if (bytes < 1000) return `${Math.round(bytes)} bytes`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1000;
  let unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000;
    unit++;
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`;
}

/** A part of a size against the whole, the unit written once when both share it: "18 of 42 MB". */
export function formatByteRange(part: number, whole: number): string {
  const total = formatBytes(whole);
  const unit = total.slice(total.lastIndexOf(' '));
  const done = part === 0 ? '0' : formatBytes(part);
  return (done.endsWith(unit) ? done.slice(0, -unit.length) : done) + ' of ' + total;
}

export function packageSizes(manifest: PackageManifest): { download: number; unpacked: number } {
  const assets = packageAssets(manifest);
  return {
    download: assets.reduce((sum, asset) => sum + asset.size_bytes, 0),
    unpacked: assets.reduce(
      (sum, asset) => sum + (asset.uncompressed_size_bytes ?? asset.size_bytes),
      0
    ),
  };
}

/** Title for an installed package other than the current release's analysis runtime; `manifest` is null when the package is damaged. */
export function packageTitle(id: string, manifest: PackageManifest | null): string {
  if (!manifest) return `Damaged download ${id}`;
  return 'runtime_id' in manifest
    ? 'Previous analyzer'
    : `Model ${manifest.package_id} (version ${manifest.version})`;
}

/** `unpackedBytes` is null when the runtime is not downloaded, 'damaged' when its files no longer verify. */
export function runtimeHelp(unpackedBytes: number | null | 'damaged'): string {
  const about =
    'Praat and Python compiled for the browser, released under the GPL. Vocal Analyzer needs it to analyze recordings.';
  if (unpackedBytes === 'damaged')
    return `${about} Its downloaded files no longer verify; it downloads again the next time you analyze a recording.`;
  if (unpackedBytes === null)
    return `${about} It downloads the first time you analyze a recording.`;
  return `${about} Removing the analyzer frees ${formatBytes(unpackedBytes)}. It downloads again the next time you analyze a recording.`;
}

/**
 * Help for the release's speaker-similarity model. `downloadBytes` is what installing it
 * downloads; `unsupported` names what the browser lacks, as BrowserSpeakerInference checks it.
 */
export function speakerModelHelp(capability: SpeakerCapability, downloadBytes: number): string {
  const about =
    'Adds speaker similarity to each new analysis: how alike your voice sounds across recordings, to a speaker-recognition model.';
  switch (capability.state) {
    case 'available':
      return `${about} Removing it keeps your results and references; analyses go without it until you install it again.`;
    case 'uninstalled':
      return `${about} Installing it downloads ${formatBytes(downloadBytes)} once.`;
    case 'unsupported':
      return 'This browser cannot run the speaker model: it needs WebAssembly and web workers.';
    case 'incompatible':
      return `This version of Vocal Analyzer cannot use the installed model (${capability.reason ?? 'unknown reason'}). Remove it, then install it again.`;
    case 'failed':
      return `The installed model could not be used (${capability.reason ?? 'unknown reason'}). Remove it, then install it again.`;
  }
}

/** Help for an installed package other than the current release's analysis runtime; `manifest` is null when the package is damaged. */
export function otherPackageHelp(manifest: PackageManifest | null): string {
  if (!manifest) return 'This download is damaged. Removing it frees the space it takes.';
  const frees = formatBytes(packageSizes(manifest).unpacked);
  return 'runtime_id' in manifest
    ? `This download belongs to an earlier version of Vocal Analyzer. Removing it frees ${frees}.`
    : `Removing this download frees ${frees}. This version of Vocal Analyzer cannot install it again.`;
}

export function damagedPackageText(): string {
  return 'Damaged: the downloaded files no longer verify.';
}

/**
 * Why a package cannot be removed now. Each analysis, live recording and download holds the
 * package only while it runs, in this tab or another tab of this site.
 */
export function packageInUseText(): string {
  return 'It is in use by an analysis, a live recording or a download in this tab or another Vocal Analyzer tab. Remove it after that finishes.';
}

export function usageText(usage: StorageUsage): string {
  if (usage.usage === null)
    return 'This browser does not report how much storage Vocal Analyzer uses.';
  if (usage.quota === null) return `Using ${formatBytes(usage.usage)}.`;
  return `Using ${formatBytes(usage.usage)} of the ${formatBytes(usage.quota)} this browser allows for this site.`;
}

export function persistenceText(persistence: StorageUsage['persistence']): string {
  switch (persistence) {
    case 'persistent':
      return 'Storage is persistent: the browser will not delete your recordings to free space.';
    case 'denied':
      return 'The browser did not grant persistent storage. It can delete your recordings when the device runs low on space, so export a backup regularly.';
    case 'unavailable':
      return 'This browser cannot keep storage persistent. Export a backup regularly.';
    case 'best-effort':
      return 'Storage is not persistent yet: the browser can delete your recordings when the device runs low on space.';
  }
}

type RestoreCounts = RestoreSummary['added'];

/**
 * Each preference section and setting a restore can replace, as the sheet names it. A name mapped
 * to null is restored without being named: the browser version has no control for it and shows
 * nothing it changes (`show_classification` applies to the installed app's command line only).
 */
const REPLACED_NAMES: Record<string, string | null> = {
  'preferences.display': 'your display choices',
  'preferences.layout': 'your Practice layout',
  'preferences.surface_display': 'your Practice feedback',
  'preferences.target_overrides': 'your bands',
  'settings.goal_profile': 'your profile',
  'settings.show_classification': null,
  'settings.pitch_range': 'your pitch range',
  'settings.formant_mode': 'your formant mode',
  'settings.sibilant_method': 'your sibilant analysis',
};

/** The names of `names` the sheet and statuses show, in order. */
function shownNames(names: string[]): string[] {
  return names.flatMap((name) => {
    const shown = REPLACED_NAMES[name];
    return shown === null ? [] : [shown ?? name];
  });
}

/** "a, b and c". */
function listed(parts: string[]): string {
  if (parts.length < 2) return parts.join('');
  return `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`;
}

function counted(counts: RestoreCounts): string {
  const plural = (count: number, one: string, many: string) =>
    `${count} ${count === 1 ? one : many}`;
  return listed(
    [
      counts.sessions ? plural(counts.sessions, 'recording', 'recordings') : '',
      counts.unfinished_analyses
        ? plural(
            counts.unfinished_analyses,
            'recording whose analysis did not finish',
            'recordings whose analysis did not finish'
          )
        : '',
      counts.practice_records
        ? plural(counts.practice_records, 'practice record', 'practice records')
        : '',
      counts.speaker_references
        ? plural(counts.speaker_references, 'speaker reference', 'speaker references')
        : '',
    ].filter(Boolean)
  );
}

/** The Confirm sheet before a restore (SETTINGS.md, "Confirm sheet, then undo"): what it adds, skips and replaces. */
export function restoreConfirm(plan: RestoreSummary): {
  title: string;
  body: string;
  confirmLabel: string;
  cancelLabel: string;
} {
  const added = counted(plan.added),
    skipped = counted(plan.skipped);
  const replaced = shownNames(plan.replaced);
  const parts = [
    added ? `Adds ${added}.` : 'Adds nothing new.',
    skipped ? `Skips ${skipped} already on this device or deleted here.` : '',
    replaced.length === 1
      ? `Replaces ${replaced[0]} with the backup's.`
      : replaced.length
        ? `Replaces these with the backup's: ${listed(replaced)}.`
        : 'Replaces none of your settings.',
    'Undo takes it back right after.',
  ];
  return {
    title: 'Restore this backup?',
    body: parts.filter(Boolean).join(' '),
    confirmLabel: 'Restore',
    cancelLabel: 'Cancel',
  };
}

/** The status line after a restore. */
export function restoreSummary(result: RestoreSummary): string {
  const added = counted(result.added);
  const replaced = shownNames(result.replaced);
  return [
    added ? `Restored ${added}.` : 'Restored the backup; it added nothing new.',
    replaced.length ? `Replaced ${listed(replaced)}.` : '',
  ]
    .filter(Boolean)
    .join(' ');
}

/** The status line after Undo: what it removed, what it put back and what it kept because it changed after the restore. */
export function undoSummary(replaced: string[], result: RestoreUndo): string {
  const removed = counted({
    sessions: result.removed.recordings,
    unfinished_analyses: 0,
    practice_records: result.removed.practice_records,
    speaker_references: result.removed.speaker_references,
  });
  const back = shownNames(replaced.filter((name) => !result.kept.includes(name)));
  const kept = shownNames(result.kept);
  return [
    'Undid the restore.',
    removed ? `Removed ${removed}.` : '',
    back.length ? `Put back ${listed(back)}.` : '',
    kept.length ? `Kept ${listed(kept)}, changed after the restore.` : '',
  ]
    .filter(Boolean)
    .join(' ');
}

export function restoredPreferencesUnreadText(reason: string): string {
  return `The restored preferences could not be read (${reason}); reload the page to apply them.`;
}

export function exportSummary(bytes: number): string {
  return `Backup downloaded (${formatBytes(bytes)}). Keep the file somewhere other than this browser.`;
}

export function backupFilename(now: Date): string {
  return `vocal-analyzer-backup-${now.toISOString().slice(0, 10)}.vab`;
}

export function unindexedText(count: number): string {
  const files = count === 1 ? '1 stored file has' : `${count} stored files have`;
  return `${files} no entry in the browser database. This happens when the browser clears its database but keeps the files. They are usually recordings whose analysis was lost: download them to keep the audio, then add them in Recordings to analyze them again.`;
}

/** The Confirm sheet's question before the current analysis runtime is removed. */
export function runtimeRemoveConfirm(): { title: string; body: string; confirmLabel: string } {
  return {
    title: 'Remove the analyzer?',
    body: 'It downloads again the next time you analyze a recording.',
    confirmLabel: 'Remove the analyzer',
  };
}

/** File extension for a stored file, from its leading bytes; `.bin` when the format is not audio. */
export function storedFileExtension(head: Uint8Array): string {
  const text = (start: number, length: number) =>
    String.fromCharCode(...head.subarray(start, start + length));
  if (text(0, 4) === 'RIFF' && text(8, 4) === 'WAVE') return '.wav';
  if (text(0, 4) === 'OggS') return '.ogg';
  if (text(0, 4) === 'fLaC') return '.flac';
  if (head[0] === 0x1a && head[1] === 0x45 && head[2] === 0xdf && head[3] === 0xa3) return '.webm';
  if (text(4, 4) === 'ftyp') return '.m4a';
  if (text(0, 3) === 'ID3' || (head[0] === 0xff && ((head[1] ?? 0) & 0xe0) === 0xe0)) return '.mp3';
  return '.bin';
}

/** Status text for the analysis runtime download; null once it is no longer downloading. */
export function runtimeDownloadStatus(progress: InstallProgress): string | null {
  if (progress.state === 'verifying')
    return `Checking the analyzer download (${formatBytes(progress.totalBytes)})`;
  if (progress.state !== 'downloading') return null;
  return `Downloading the analyzer, once: ${formatBytes(progress.receivedBytes)} of ${formatBytes(progress.totalBytes)}`;
}
