import { storedFileExtension } from './application/audio-layout';
// The browser build's Settings sections, Storage and backup (storage use, backup export and
// restore, files without a database entry) and Analyzer (the downloaded packages).
import { device } from './application/bootstrap';
import type { DeviceOperations } from './application/device';
import type { RestoreSummary } from './storage/restore-plan';
import * as DL from './packages/device-logic';
import { button } from './components/button';
import { confirmSheet } from './components/confirm-sheet';
import { pendingDeletes } from './pending-deletes';
import { setControlLocked } from './shared/control-lock';
import { downloadBlob, el, errorMessage } from './shared/dom-helpers';
import { createPackageControls } from './packages/controls';
import { PackageDamagedError } from './packages/installer';
import { settingRow } from './settings-row';

// The controls of the sections marked data-browser-settings.
interface DeviceControls {
  usage: HTMLParagraphElement;
  persistence: HTMLParagraphElement;
  persistBtn: HTMLButtonElement;
  backupStatus: HTMLParagraphElement;
  importInput: HTMLInputElement;
  restoreBtn: HTMLButtonElement;
  unindexedRow: HTMLDivElement;
  unindexedText: HTMLDivElement;
  unindexedStatus: HTMLParagraphElement;
  packages: HTMLDivElement;
}
const deviceUi = {} as DeviceControls;
let deviceOps: DeviceOperations | null = null;

// Called after a restore and its undo, to read the preferences and settings again.
let onRestored: () => Promise<unknown> = () => Promise.resolve();
// Called when what the sections' summaries name changed.
let onChanged: () => void = () => undefined;
// What the Summary rows name: the last storage reading, and the runtime's unpacked size, or null
// when it is not downloaded, or 'damaged'; undefined until read.
type StorageUsage = Awaited<ReturnType<DeviceOperations['usage']>>;
const shown: { usage: StorageUsage | null; runtime: number | null | 'damaged' | undefined } = {
  usage: null,
  runtime: undefined,
};

export function deviceState() {
  return { ...shown, unindexed: unindexedCount() };
}

// Stray files whose delete is pending are counted as gone.
const STRAY_FILES = 'stray-files';
function unindexedCount() {
  return deviceOps && !pendingDeletes.isPending(STRAY_FILES)
    ? deviceOps.unindexedFiles().length
    : 0;
}

/** Moves focus to Undo when it is on `row`, which is about to be hidden. */
function keepFocusFrom(row: HTMLElement) {
  if (row.contains(document.activeElement)) pendingDeletes.focusUndo();
}

/** Builds the two sections' content; `changed` runs when what their summaries name changes. */
export function buildDeviceSections(afterRestore: () => Promise<unknown>, changed: () => void) {
  onRestored = afterRestore;
  onChanged = changed;
  const action = (label: string, onPress: () => void) =>
    button({ label, kind: 'secondary', dense: true, onPress });
  deviceUi.usage = el('p', { class: 'va-body', text: 'Checking storage use…' });
  deviceUi.persistence = el('p', { class: 'va-caption', attrs: { role: 'status' } });
  deviceUi.persistBtn = action('Keep storage persistent', requestPersistence);
  deviceUi.persistBtn.style.visibility = 'hidden';
  // The Storage use row is as tall from the start as once the store has answered, so the
  // Backup buttons below it stay where a reader first sees them.
  const usageSizes = [
    DL.usageText({ usage: null, quota: null, persistence: 'unavailable' }),
    DL.usageText({ usage: 888e6, quota: 888e9, persistence: 'unavailable' }),
  ];
  const persistenceSizes = (['persistent', 'best-effort', 'denied', 'unavailable'] as const).map(
    DL.persistenceText
  );
  deviceUi.backupStatus = el('p', { class: 'va-caption', attrs: { role: 'status' } });
  deviceUi.importInput = el('input', {
    attrs: { type: 'file', accept: '.vab', hidden: true, 'aria-label': 'Backup file' },
    on: {
      change: function () {
        if (this.files && this.files[0]) void restoreBackup(this.files[0]);
      },
    },
  });
  deviceUi.restoreBtn = action('Restore backup', () => deviceUi.importInput.click());
  deviceUi.unindexedText = el('p', { class: 'va-caption' });
  deviceUi.unindexedStatus = el('p', { class: 'va-caption', attrs: { role: 'status' } });
  deviceUi.unindexedRow = el('div', {
    class: 'va-setting',
    children: [
      el('div', {
        class: 'va-setting__text',
        children: [
          el('div', { class: 'va-setting__label', text: 'Files without a database entry' }),
          deviceUi.unindexedText,
          deviceUi.unindexedStatus,
        ],
      }),
      el('div', {
        class: 'va-setting__control',
        children: [
          action('Download files', () => {
            void downloadUnindexed();
          }),
          action('Delete files', deleteUnindexed),
        ],
      }),
    ],
  });
  deviceUi.unindexedRow.hidden = true;
  deviceUi.packages = el('div', {});

  const storage = [
    settingRow(
      'Storage use',
      'Recordings, results and downloads are stored in this browser.',
      el('div', {
        class: 'va-setting__stack',
        children: [
          reserveSpace(deviceUi.usage, 'va-body', usageSizes),
          reserveSpace(deviceUi.persistence, 'va-caption', persistenceSizes),
          deviceUi.persistBtn,
        ],
      })
    ),
    settingRow(
      'Backup',
      'Export saves your recordings, results, settings and practice records in one .vab file. ' +
        "Restore adds what is missing on this device and replaces your settings with the backup's.",
      el('div', {
        class: 'va-setting__stack',
        children: [
          el('div', {
            class: 'va-setting__control',
            children: [action('Export backup', exportBackup), deviceUi.restoreBtn],
          }),
          deviceUi.importInput,
          deviceUi.backupStatus,
        ],
      })
    ),
    deviceUi.unindexedRow,
  ];
  const runtime = [
    el('p', {
      class: 'va-caption',
      text: 'Analysis runs in this browser with downloads from this site, stored with your recordings.',
    }),
    deviceUi.packages,
  ];
  return { storage, runtime };
}

// The runtime download that another surface or the update at startup runs, followed so the
// Analyzer section shows the runtime once it is installed.
let unwatchRuntimeDownload: (() => void) | null = null;

export function loadDevice() {
  if (!device) return;
  return device().then(
    function (operations) {
      deviceOps = operations;
      unwatchRuntimeDownload?.();
      unwatchRuntimeDownload = operations.watchRuntimeDownload(function (progress) {
        if (progress.state === 'installed') {
          void renderPackages();
          refreshUsage();
        }
      });
      refreshUsage();
      renderUnindexed();
      return renderPackages();
    },
    function (err) {
      deviceUi.usage.textContent = errorMessage(err);
    }
  );
}

function showUsage(usage: StorageUsage) {
  shown.usage = usage;
  onChanged();
  deviceUi.usage.textContent = DL.usageText(usage);
  deviceUi.persistence.textContent = DL.persistenceText(usage.persistence);
  deviceUi.persistBtn.style.visibility =
    usage.persistence === 'persistent' || usage.persistence === 'unavailable' ? 'hidden' : '';
}

function refreshUsage() {
  if (!deviceOps) return;
  deviceOps.usage().then(showUsage, function (err) {
    deviceUi.usage.textContent = errorMessage(err);
  });
}

function requestPersistence() {
  if (!deviceOps) return;
  setControlLocked(deviceUi.persistBtn, true);
  deviceOps
    .usage(true)
    .then(showUsage, function (err) {
      deviceUi.persistence.textContent = errorMessage(err);
    })
    .finally(function () {
      setControlLocked(deviceUi.persistBtn, false);
    });
}

// Export and restore wait for the store to open rather than using deviceOps, so a click or a
// file chosen while this browser's storage is still opening is carried out, not dropped.
function exportBackup() {
  if (!device) return;
  deviceUi.backupStatus.textContent = 'Preparing the backup…';
  device()
    .then(function (operations) {
      return operations.exportBackup();
    })
    .then(
      function (blob) {
        downloadBlob(blob, DL.backupFilename(new Date()));
        deviceUi.backupStatus.textContent = DL.exportSummary(blob.size);
      },
      function (err) {
        deviceUi.backupStatus.textContent = 'Export failed: ' + errorMessage(err);
      }
    );
}

// Restore (SETTINGS.md, "Confirm sheet, then undo"): a dry run, the Confirm sheet naming what is
// added and what is replaced, the restore, then the undo bar. The restore is written before the bar
// shows; Undo calls the restore's undo, and the bar ending or leaving Settings keeps the restore.
async function restoreBackup(file: File) {
  if (!device) return;
  const status = deviceUi.backupStatus;
  status.textContent = 'Checking ' + file.name + '…';
  deviceUi.importInput.value = '';
  let operations: DeviceOperations, result: RestoreSummary;
  try {
    operations = await device();
    const plan = await operations.restoreBackup(file, { dryRun: true });
    // The check is done; the sheet says what it found.
    status.textContent = '';
    if (!(await confirmSheet(DL.restoreConfirm(plan), deviceUi.restoreBtn))) {
      status.textContent = 'Nothing was restored.';
      return;
    }
    status.textContent = 'Restoring ' + file.name + '…';
    result = await operations.restoreBackup(file);
  } catch (err) {
    status.textContent = 'Restore failed: ' + errorMessage(err);
    return;
  }
  showRestored(DL.restoreSummary(result));
  pendingDeletes.defer({
    keys: ['backup-restore'],
    label: file.name,
    undoMessage: 'Restored ' + file.name,
    hide() {},
    commit: () => Promise.resolve(),
    restore() {
      void undoRestore(operations, result.replaced);
    },
  });
}

async function undoRestore(operations: DeviceOperations, replaced: string[]) {
  deviceUi.backupStatus.textContent = 'Undoing the restore…';
  try {
    showRestored(DL.undoSummary(replaced, await operations.undoRestore()));
  } catch (err) {
    deviceUi.backupStatus.textContent = 'Undo failed: ' + errorMessage(err);
  }
}

/** Shows `summary`, then reads the preferences and settings again so every surface uses them. */
function showRestored(summary: string) {
  deviceUi.backupStatus.textContent = summary;
  refreshUsage();
  onRestored().catch(function (err) {
    deviceUi.backupStatus.textContent =
      summary + ' ' + DL.restoredPreferencesUnreadText(errorMessage(err));
  });
}

function renderUnindexed() {
  const count = unindexedCount();
  deviceUi.unindexedRow.hidden = count === 0;
  deviceUi.unindexedText.textContent = count ? DL.unindexedText(count) : '';
  onChanged();
}

async function downloadUnindexed() {
  if (!deviceOps) return;
  const ids = deviceOps.unindexedFiles();
  try {
    for (const id of ids) {
      const blob = await deviceOps.readUnindexedFile(id);
      const head = new Uint8Array(await blob.slice(0, 16).arrayBuffer());
      downloadBlob(blob, 'vocal-analyzer-file-' + id + storedFileExtension(head));
    }
    deviceUi.unindexedStatus.textContent =
      'Downloaded ' + ids.length + ' file' + (ids.length === 1 ? '' : 's') + '.';
  } catch (err) {
    deviceUi.unindexedStatus.textContent = 'Download failed: ' + errorMessage(err);
  }
}

// SETTINGS.md "Destructive actions": the files go at once with the undo bar, and are deleted when
// the bar ends or the page is left.
function deleteUnindexed() {
  const operations = deviceOps;
  if (!operations) return;
  const ids = operations.unindexedFiles();
  if (!ids.length) return;
  deviceUi.unindexedStatus.textContent = '';
  pendingDeletes.defer({
    keys: [STRAY_FILES],
    label: ids.length + (ids.length === 1 ? ' stray file' : ' stray files'),
    hide() {
      keepFocusFrom(deviceUi.unindexedRow);
      renderUnindexed();
    },
    commit: () => operations.removeUnindexedFiles(ids),
    restore: renderUnindexed,
    committed() {
      renderUnindexed();
      refreshUsage();
    },
    failed(err) {
      deviceUi.unindexedStatus.textContent = 'Delete failed: ' + errorMessage(err);
    },
  });
}

// A package list read before an install or removal can finish after the render that follows the
// change; only the latest render may draw, or Settings shows the state from before it.
let latestPackagesRender = 0;

function renderPackages() {
  const operations = deviceOps;
  if (!operations) return;
  const release = operations.release;
  const call = ++latestPackagesRender;
  return operations.packages.list().then(
    function (installed) {
      if (call !== latestPackagesRender) return;
      while (deviceUi.packages.firstChild)
        deviceUi.packages.removeChild(deviceUi.packages.firstChild);
      const changed = function () {
        void renderPackages();
        refreshUsage();
      };
      const runtimeControls = createPackageControls({
        id: release.runtimeId,
        manifestUrl: release.runtimeManifestUrl,
        expectedManifestSha256: release.runtimeManifestSha256,
        title: 'Analyzer',
        heading: false,
        installer: operations.packages,
        remove: removeRuntime,
        onChange: changed,
      });
      const statusRead = [runtimeControls.ready];
      const runtime = installed.find(function (item) {
        return item.id === release.runtimeId;
      });
      shown.runtime = !runtime
        ? null
        : runtime instanceof PackageDamagedError
          ? 'damaged'
          : DL.packageSizes(runtime.manifest).unpacked;
      onChanged();
      deviceUi.packages.appendChild(
        el('div', {
          attrs: { 'data-package': release.runtimeId },
          children: [
            runtimeControls.element,
            el('p', { class: 'va-caption', text: DL.runtimeHelp(shown.runtime ?? null) }),
          ],
        })
      );
      const speaker = release.speakerPackage;
      if (speaker) {
        const speakerControls = createPackageControls({
          id: speaker.packageId,
          manifestUrl: speaker.manifestUrl,
          expectedManifestSha256: speaker.manifestSha256,
          title: 'Speaker similarity model',
          installer: operations.packages,
          remove: () => operations.removeSpeakerModel().then(() => true),
          onChange: changed,
        });
        const help = el('p', { class: 'va-caption' });
        statusRead.push(
          speakerControls.ready,
          operations.speakerCapability().then(
            function (capability) {
              help.textContent = DL.speakerModelHelp(capability, speaker.downloadBytes);
            },
            function (err) {
              help.textContent = errorMessage(err);
            }
          )
        );
        deviceUi.packages.appendChild(
          el('div', {
            attrs: { 'data-package': speaker.packageId },
            children: [speakerControls.element, help],
          })
        );
      }
      // Other packages are offered for removal only: an earlier release's runtime or model is not
      // used again.
      // A removal waiting on its undo bar keeps the package off the list.
      installed
        .filter(function (item) {
          return (
            item.id !== release.runtimeId &&
            item.id !== speaker?.packageId &&
            !pendingDeletes.isPending(packageKey(item.id))
          );
        })
        .forEach(function (item) {
          const manifest = item instanceof PackageDamagedError ? null : item.manifest;
          const title = DL.packageTitle(item.id, manifest);
          const row = el('div', { attrs: { 'data-package': item.id } });
          const controls = createPackageControls({
            id: item.id,
            title,
            installer: operations.packages,
            remove: () =>
              removeLater(row, item.id, title, () => operations.packages.remove(item.id)),
            onChange: changed,
          });
          statusRead.push(controls.ready);
          row.append(
            controls.element,
            el('p', { class: 'va-caption', text: DL.otherPackageHelp(manifest) })
          );
          deviceUi.packages.appendChild(row);
        });
      // Settings is shown once each package's status line is filled in (settings.ts activate).
      return Promise.all(statusRead).then(() => undefined);
    },
    function (err) {
      if (call !== latestPackagesRender) return;
      deviceUi.packages.textContent = 'The downloads could not be listed: ' + errorMessage(err);
    }
  );
}

// SETTINGS.md "Destructive actions": the current runtime asks first, since analyses need it; it
// downloads again on the next analysis. True when it was removed.
async function removeRuntime(): Promise<boolean> {
  const operations = deviceOps;
  if (!operations || !(await confirmSheet(DL.runtimeRemoveConfirm()))) return false;
  await operations.packages.remove(operations.release.runtimeId);
  return true;
}

const packageKey = (id: string) => 'package:' + id;

// An earlier release's package goes at once with the undo bar and is removed when the bar ends or
// the page is left. Settles true once removed and false on Undo; a failed removal rejects, so
// the package's controls say why.
function removeLater(
  row: HTMLElement,
  id: string,
  title: string,
  remove: () => Promise<void>
): Promise<boolean> {
  return new Promise((resolve, reject) => {
    pendingDeletes.defer({
      keys: [packageKey(id)],
      label: title,
      undoMessage: 'Removed ' + title,
      hide() {
        keepFocusFrom(row);
        row.hidden = true;
      },
      commit: remove,
      // A list drawn while the bar was up left this row out; draw it again.
      restore() {
        if (row.isConnected) row.hidden = false;
        else void renderPackages();
      },
      committed: () => resolve(true),
      undone: () => resolve(false),
      failed: reject,
    });
  });
}

// Puts `text` in a box as large as the longest of `sizes` at the current width and text size.
function reserveSpace(text: HTMLElement, textClass: string, sizes: string[]) {
  return el('div', {
    class: 'text-reserve',
    children: [
      ...sizes.map((size) =>
        el('div', { class: textClass, attrs: { 'data-size': size, 'aria-hidden': 'true' } })
      ),
      text,
    ],
  });
}
