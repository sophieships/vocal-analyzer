// Browser-only Settings sections: storage use, backup export and import, files without a
// database entry, and the downloaded packages.
import { device } from './application/bootstrap';
import type { DeviceOperations } from './application/device';
import * as DL from './packages/device-logic';
import { confirmSheet } from './components/confirm-sheet';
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
  unindexedRow: HTMLDivElement;
  unindexedText: HTMLDivElement;
  unindexedStatus: HTMLParagraphElement;
  packages: HTMLDivElement;
}
let deviceUi = {} as DeviceControls;
let deviceOps: DeviceOperations | null = null;

// Called after an import; resolves to whether the import replaced unsaved edits in the form.
let onImported: () => Promise<boolean> = async () => false;

export function buildDeviceSections(main: HTMLElement, afterImport: () => Promise<boolean>) {
  onImported = afterImport;
  const button = (text: string, onClick: () => void) => el("button", {
    class: "btn-ghost rounded-lg px-4 h-9 text-sm shrink-0", text, attrs: { type: "button" }, on: { click: onClick } });
  deviceUi.usage = el("p", { class: "text-sm", text: "Checking storage use…" });
  deviceUi.persistence = el("p", { class: "set-help", attrs: { role: "status" } });
  deviceUi.persistBtn = button("Keep storage persistent", requestPersistence);
  deviceUi.persistBtn.style.visibility = "hidden";
  // The Storage use row is as tall from the start as once the store has answered, so the
  // Backup buttons below it stay where a reader first sees them.
  const usageSizes = [
    DL.usageText({ usage: null, quota: null, persistence: "unavailable" }),
    DL.usageText({ usage: 888e6, quota: 888e9, persistence: "unavailable" }),
  ];
  const persistenceSizes = (["persistent", "best-effort", "denied", "unavailable"] as const).map(DL.persistenceText);
  deviceUi.backupStatus = el("p", { class: "set-help", attrs: { role: "status" } });
  deviceUi.importInput = el("input", { attrs: { type: "file", accept: ".vab", hidden: true, "aria-label": "Backup file" },
    on: { change: function () { if (this.files && this.files[0]) importBackup(this.files[0]); } } });
  deviceUi.unindexedText = el("div", { class: "set-help" });
  deviceUi.unindexedStatus = el("p", { class: "set-help", attrs: { role: "status" } });
  deviceUi.unindexedRow = el("div", { class: "set-row", children: [
    el("div", { class: "min-w-0", children: [
      el("div", { class: "set-label", text: "Files without a database entry" }), deviceUi.unindexedText, deviceUi.unindexedStatus,
    ] }),
    el("div", { class: "flex flex-wrap gap-2 shrink-0", children: [
      button("Download files", downloadUnindexed), button("Delete files", deleteUnindexed),
    ] }),
  ] });
  deviceUi.unindexedRow.hidden = true;
  deviceUi.packages = el("div", {});

  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-browser-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Storage on this device" }),
    settingRow("Storage use",
      "Recordings, analysis results and downloaded packages are stored in this browser, not on a server. "
      + "Unless storage is persistent, the browser can delete them when the device runs low on space.",
      el("div", { class: "flex flex-col items-end gap-2 shrink-0", style: "max-width:22rem",
        children: [reserveSpace(deviceUi.usage, "text-sm", usageSizes),
          reserveSpace(deviceUi.persistence, "set-help", persistenceSizes), deviceUi.persistBtn] })),
    settingRow("Backup",
      "Export saves every recording with its audio and results, your preferences and your practice records in one .vab file. "
      + "Import adds the recordings from a backup that are not on this device; it never replaces data saved here.",
      el("div", { class: "flex flex-col items-end gap-2 shrink-0", style: "max-width:22rem", children: [
        el("div", { class: "flex flex-wrap gap-2", children: [
          button("Export backup", exportBackup),
          button("Import backup", () => deviceUi.importInput.click()),
        ] }),
        deviceUi.importInput, deviceUi.backupStatus,
      ] })),
    deviceUi.unindexedRow,
  ] }));

  main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-browser-settings": "", hidden: true }, children: [
    el("p", { class: "kicker mb-2", text: "Downloaded packages" }),
    el("p", { class: "set-help mb-2", text:
      "Analysis runs in this browser with packages downloaded from this site. They are stored with your recordings." }),
    deviceUi.packages,
  ] }));
}

export function loadDevice() {
  if (!device) return;
  return device().then(function (operations) {
    deviceOps = operations;
    refreshUsage();
    renderUnindexed();
    return renderPackages();
  }, function (err) {
    deviceUi.usage.textContent = errorMessage(err);
  });
}

function showUsage(usage: Awaited<ReturnType<DeviceOperations["usage"]>>) {
  deviceUi.usage.textContent = DL.usageText(usage);
  deviceUi.persistence.textContent = DL.persistenceText(usage.persistence);
  deviceUi.persistBtn.style.visibility =
    usage.persistence === "persistent" || usage.persistence === "unavailable" ? "hidden" : "";
}

function refreshUsage() {
  if (!deviceOps) return;
  deviceOps.usage().then(showUsage, function (err) { deviceUi.usage.textContent = errorMessage(err); });
}

function requestPersistence() {
  if (!deviceOps) return;
  deviceUi.persistBtn.disabled = true;
  deviceOps.usage(true).then(showUsage, function (err) { deviceUi.persistence.textContent = errorMessage(err); })
    .finally(function () { deviceUi.persistBtn.disabled = false; });
}

// Export and import wait for the store to open rather than using deviceOps, so a click or a
// file chosen while this browser's storage is still opening is carried out, not dropped.
function exportBackup() {
  if (!device) return;
  deviceUi.backupStatus.textContent = "Preparing the backup…";
  device().then(function (operations) { return operations.exportBackup(); }).then(function (blob) {
    downloadBlob(blob, DL.backupFilename(new Date()));
    deviceUi.backupStatus.textContent = DL.exportSummary(blob.size);
  }, function (err) {
    deviceUi.backupStatus.textContent = "Export failed: " + errorMessage(err);
  });
}

function importBackup(file: File) {
  if (!device) return;
  deviceUi.backupStatus.textContent = "Importing " + file.name + "…";
  deviceUi.importInput.value = "";
  device().then(function (operations) { return operations.importBackup(file); }).then(function (result) {
    const summary = DL.importSummary(result);
    deviceUi.backupStatus.textContent = summary;
    refreshUsage();
    onImported().then(function (replacedEdits) {
      if (replacedEdits) deviceUi.backupStatus.textContent = summary + " " + DL.importReplacedEditsText();
    }, function (err) {
      deviceUi.backupStatus.textContent = summary + " " + DL.importPreferencesUnreadText(errorMessage(err));
    });
  }, function (err) {
    deviceUi.backupStatus.textContent = "Import failed: " + errorMessage(err);
  });
}

function renderUnindexed() {
  const count = deviceOps ? deviceOps.unindexedFiles().length : 0;
  deviceUi.unindexedRow.hidden = count === 0;
  deviceUi.unindexedText.textContent = count ? DL.unindexedText(count) : "";
}

async function downloadUnindexed() {
  if (!deviceOps) return;
  const ids = deviceOps.unindexedFiles();
  try {
    for (const id of ids) {
      const blob = await deviceOps.readUnindexedFile(id);
      const head = new Uint8Array(await blob.slice(0, 16).arrayBuffer());
      downloadBlob(blob, "vocal-analyzer-file-" + id + DL.storedFileExtension(head));
    }
    deviceUi.unindexedStatus.textContent = "Downloaded " + ids.length + " file" + (ids.length === 1 ? "" : "s") + ".";
  } catch (err) {
    deviceUi.unindexedStatus.textContent = "Download failed: " + errorMessage(err);
  }
}

async function deleteUnindexed() {
  const operations = deviceOps;
  if (!operations) return;
  const ids = operations.unindexedFiles();
  if (!ids.length || !await confirmSheet(DL.unindexedDeleteConfirm(ids.length))) return;
  operations.removeUnindexedFiles(ids).then(function () {
    deviceUi.unindexedStatus.textContent = "";
    renderUnindexed();
    refreshUsage();
  }, function (err) {
    deviceUi.unindexedStatus.textContent = "Delete failed: " + errorMessage(err);
  });
}

// A package list read before an install or removal can finish after the render that follows the
// change; only the latest render may draw, or Settings shows the state from before it (#653).
let latestPackagesRender = 0;

function renderPackages() {
  const operations = deviceOps;
  if (!operations) return;
  const release = operations.release;
  const call = ++latestPackagesRender;
  return operations.packages.list().then(function (installed) {
    if (call !== latestPackagesRender) return;
    while (deviceUi.packages.firstChild) deviceUi.packages.removeChild(deviceUi.packages.firstChild);
    const changed = function () { renderPackages(); refreshUsage(); };
    const runtimeControls = createPackageControls({ id: release.runtimeId, manifestUrl: release.runtimeManifestUrl,
      expectedManifestSha256: release.runtimeManifestSha256, title: "Analysis runtime",
      installer: operations.packages, onChange: changed });
    const statusRead = [runtimeControls.ready];
    const runtime = installed.find(function (item) { return item.id === release.runtimeId; });
    deviceUi.packages.appendChild(el("div", { attrs: { "data-package": release.runtimeId }, children: [
      runtimeControls.element,
      el("p", { class: "set-help", text: DL.runtimeHelp(!runtime ? null
        : runtime instanceof PackageDamagedError ? "damaged" : DL.packageSizes(runtime.manifest).unpacked) }),
      el("nav", { class: "flex items-center gap-4 text-sm mt-2", attrs: { "aria-label": "Analysis runtime source code and licenses" }, children: [
        el("a", { class: "underline underline-offset-2", text: "Source code and licenses", attrs: { href: release.sourcesUrl } }),
        el("a", { class: "underline underline-offset-2", text: "Notices", attrs: { href: release.noticesUrl } }),
      ] }),
    ] }));
    // Other packages are offered for removal only: an earlier release's runtime is not used
    // again, and this release publishes no model packages (speaker similarity is not in the
    // browser version yet).
    installed.filter(function (item) { return item.id !== release.runtimeId; }).forEach(function (item) {
      const manifest = item instanceof PackageDamagedError ? null : item.manifest;
      const controls = createPackageControls({ id: item.id, title: DL.packageTitle(item.id, manifest),
        installer: operations.packages, onChange: changed });
      statusRead.push(controls.ready);
      deviceUi.packages.appendChild(el("div", { attrs: { "data-package": item.id }, children: [
        controls.element,
        el("p", { class: "set-help", text: DL.otherPackageHelp(manifest) }),
      ] }));
    });
    // Settings is shown once each package's status line is filled in (settings.ts activate).
    return Promise.all(statusRead).then(() => undefined);
  }, function (err) {
    if (call !== latestPackagesRender) return;
    deviceUi.packages.textContent = "Installed packages could not be listed: " + errorMessage(err);
  });
}

// Puts `text` in a box as large as the longest of `sizes` at the current width and text size.
function reserveSpace(text: HTMLElement, textClass: string, sizes: string[]) {
  return el("div", { class: "text-reserve", children: [
    ...sizes.map(size => el("div", { class: textClass, attrs: { "data-size": size, "aria-hidden": "true" } })),
    text,
  ] });
}
