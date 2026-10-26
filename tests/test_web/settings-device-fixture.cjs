// The browser storage device Settings drives in test_settings_static.py: an in-memory
// fake of the device operations, and the scripted interactions with its sections.
const settle = async (n = 12) => {
  for (let i = 0; i < n; i++) await new Promise((r) => setImmediate(r));
};
// Waits up to five seconds for `condition`; the caller records the state either way.
const waitFor = async (condition) => {
  const deadline = Date.now() + 5000;
  while (!condition() && Date.now() < deadline) await new Promise((r) => setTimeout(r, 5));
};
const RUNTIME_ID = 'runtime-1';
const MODEL_ID = 'speaker@2';

// Browser-only storage operations with in-memory state; `log` records what Settings asked for.
// `importPreferences` stands for the preferences a backup import writes to storage.
function fakeDevice(window, spec, log, importPreferences) {
  const installed = new Map([
    [RUNTIME_ID, { id: RUNTIME_ID, manifestUrl: '/packages/runtime-1/manifest.json', manifest: {
      schema_version: 1, runtime_id: RUNTIME_ID,
      pyodide: { files: [{
        path: 'pyodide.wasm', sha256: '', size_bytes: 10000000, uncompressed_size_bytes: 24000000,
      }] },
      parselmouth: { path: 'parselmouth.whl', sha256: '', size_bytes: 1000000 },
      application: { path: 'app.whl', sha256: '', size_bytes: 300000 },
    } }],
    [MODEL_ID, { id: MODEL_ID, manifestUrl: '/packages/speaker/manifest.json', manifest: {
      schema_version: 1, kind: 'model', package_id: 'speaker', version: '2',
      assets: [{ path: 'model.onnx', sha256: '', size_bytes: 26400000 }],
    } }],
  ]);
  let unindexed = ['file-a', 'file-b'];
  return {
    state: { runtimeInUse: true },
    release: { runtimeId: RUNTIME_ID, runtimeManifestUrl: 'http://localhost/runtime/manifest.json',
      runtimeManifestSha256: 'a'.repeat(64), noticesUrl: 'http://localhost/runtime/NOTICES.md',
      sourcesUrl: 'http://localhost/sources.html' },
    watchRuntimeDownload: () => () => {},
    packages: {
      status: async (id) => installed.get(id) || null,
      list: async () => [...installed.values()],
      install: async () => { throw new Error('install is not part of this scenario'); },
      remove: async function (id) {
        log.removedPackages.push(id);
        if (id === RUNTIME_ID && this.owner.state.runtimeInUse) {
          throw new window.fixture.PackageInUseError(id);
        }
        installed.delete(id);
      },
    },
    usage: async (request) => {
      log.usageRequests.push(!!request);
      return { usage: 42000000, quota: 1200000000,
        persistence: request ? (spec.grant ? 'persistent' : 'denied') : 'best-effort' };
    },
    exportBackup: async () => new window.Blob(['backup bytes']),
    importBackup: async (file) => {
      if (spec.import_fails) throw new window.Error('the file is not a backup');
      log.imported.push(file.name);
      importPreferences();
      return { imported: 2, skipped: 1 };
    },
    unindexedFiles: () => [...unindexed],
    readUnindexedFile: async (id) =>
      new window.Blob([id === 'file-a' ? 'RIFF\0\0\0\0WAVE' : 'OggS']),
    removeUnindexedFiles: async (ids) => {
      log.removedFiles.push(...ids);
      unindexed = unindexed.filter((id) => !ids.includes(id));
    },
  };
}

async function driveDevice(window, scenario, device, log) {
  const doc = window.document;
  const button = (root, text) => Array.from(root.querySelectorAll('button'))
    .find((b) => b.textContent === text && !b.hidden);
  const rowOf = (text) => button(doc, text).closest('.set-row');
  const entry = (id) => doc.querySelector(`[data-package="${id}"]`);
  const help = (id) => entry(id) && entry(id).querySelector('p.set-help').textContent;
  const out = { downloads: [], confirms: [] };
  window.URL.createObjectURL = (blob) => `blob:fixture/${out.downloads.length}`;
  window.URL.revokeObjectURL = () => {};
  // jsdom's Blob has no arrayBuffer(); every supported browser does.
  if (!window.Blob.prototype.arrayBuffer) {
    window.Blob.prototype.arrayBuffer = function () {
      return new Promise((resolve) => {
        const reader = new window.FileReader();
        reader.onload = () => resolve(reader.result);
        reader.readAsArrayBuffer(this);
      });
    };
  }
  doc.addEventListener('click', (event) => {
    const link = event.target;
    if (link.tagName !== 'A' || !link.download) return;
    out.downloads.push(link.download);
    event.preventDefault();
  }, true);
  // Answers the Confirm sheet the delete opens, and records what it asked.
  const answerSheet = (choice) => {
    const sheet = doc.querySelector('[role="dialog"]');
    out.confirms.push({
      title: sheet.querySelector('h2').textContent,
      body: sheet.querySelector('p').textContent,
      buttons: Array.from(sheet.querySelectorAll('button'), (b) => b.textContent),
      focused: doc.activeElement.textContent,
    });
    button(sheet, choice).click();
  };
  const persistBtn = button(doc, 'Keep storage persistent');
  const storageRow = persistBtn.parentElement;
  out.initial = {
    usage: storageRow.querySelector('p.text-sm').textContent,
    persistence: storageRow.querySelector('p[role=status]').textContent,
    packageTitles: Array.from(doc.querySelectorAll('[data-package] h2')).map((h) => h.textContent),
    packageStatus: Array.from(doc.querySelectorAll('[data-package] section p[role=status]'))
      .map((p) => p.textContent),
    runtimeHelp: help(RUNTIME_ID),
    modelHelp: help(MODEL_ID),
    runtimeLinks: Array.from(entry(RUNTIME_ID).querySelectorAll('nav a'))
      .map((a) => [a.textContent, a.getAttribute('href')]),
    unindexedHidden: rowOf('Delete files').hidden,
    unindexedText: rowOf('Delete files').querySelector('.set-help').textContent,
  };
  persistBtn.click();
  await settle();
  out.persistence = storageRow.querySelector('p[role=status]').textContent;
  out.persistButtonHidden = persistBtn.style.visibility === 'hidden';

  button(doc, 'Export backup').click();
  await settle();
  const backupStatus = rowOf('Export backup').querySelector('p[role=status]');
  out.exportStatus = backupStatus.textContent;
  out.exportDownloads = [...out.downloads];

  const input = doc.querySelector('input[type=file][accept=".vab"]');
  const backup = new window.File(['vab'], 'old-phone.vab');
  Object.defineProperty(input, 'files', { configurable: true, value: [backup] });
  if (scenario.device.edit_before_import) {
    doc.querySelector('button[data-value="full"]').click();
    await settle();
  }
  const readsBeforeImport = log.preferenceReads;
  input.dispatchEvent(new window.Event('change', { bubbles: true }));
  await settle(24);
  out.importStatus = backupStatus.textContent;
  out.afterImport = {
    preferenceReads: log.preferenceReads - readsBeforeImport,
    sharedResonanceUnit: window.fixture.prefs.get().display.resonance_unit,
    shownResonanceUnit: doc
      .querySelector('button.on[data-value="vtl_cm"], button.on[data-value="dispersion_hz"]')
      .getAttribute('data-value'),
    shownTimelineZoom: doc
      .querySelector('button.on[data-value="full"], button.on[data-value="phrase"]')
      .getAttribute('data-value'),
    sharedGenderDefault: window.fixture.genderPrefs.globalDefault(),
    genderSwitch: doc.querySelector('[role="switch"]').getAttribute('aria-checked'),
  };
  const saveButton = Array.from(doc.querySelectorAll('button'))
    .find((b) => b.textContent === 'Save changes');
  const patchesBeforeSave = log.preferencePatches.length;
  saveButton.click();
  await settle();
  out.afterImport.patchesFromSave = log.preferencePatches.slice(patchesBeforeSave);

  button(entry(RUNTIME_ID), 'Remove package').click();
  await settle();
  out.inUseStatus = entry(RUNTIME_ID).querySelector('section p[role=status]').textContent;
  device.state.runtimeInUse = false;
  button(entry(RUNTIME_ID), 'Remove package').click();
  await settle(24);
  out.afterRemoval = {
    runtimeHelp: help(RUNTIME_ID),
    runtimeInstallVisible: !!button(entry(RUNTIME_ID), 'Install'),
  };
  out.modelButtons = Array.from(entry(MODEL_ID).querySelectorAll('button'))
    .filter((b) => !b.hidden).map((b) => b.textContent);
  button(entry(MODEL_ID), 'Remove package').click();
  await settle(24);
  out.modelEntryPresent = !!entry(MODEL_ID);

  out.downloads = [];
  button(doc, 'Download files').click();
  await settle();
  out.unindexedDownloads = out.downloads;
  out.unindexedStatus = rowOf('Delete files').querySelector('p[role=status]').textContent;
  button(doc, 'Delete files').click();
  answerSheet('Keep it');
  await settle();
  out.removedAfterDeclining = [...log.removedFiles];
  button(doc, 'Delete files').click();
  answerSheet('Delete 2 stored files');
  await settle();
  out.unindexedHiddenAfterDelete = Array.from(doc.querySelectorAll('.set-row'))
    .find((row) => row.textContent.includes('Files without a database entry')).hidden;
  return out;
}

// Chooses a backup while this browser's storage is still opening, then lets it open.
async function importBeforeStoreOpens(window, openStore, log) {
  const input = window.document.querySelector('input[type=file][accept=".vab"]');
  const status = input.parentElement.querySelector('p[role=status]');
  Object.defineProperty(input, 'files', { configurable: true,
    value: [new window.File(['vab'], 'old-phone.vab')] });
  input.dispatchEvent(new window.Event('change', { bubbles: true }));
  await settle();
  const beforeOpen = { status: status.textContent, imported: [...log.imported] };
  openStore();
  await waitFor(() => status.textContent.startsWith('Imported'));
  return { beforeOpen, afterOpen: { status: status.textContent, imported: [...log.imported] } };
}

module.exports = { settle, waitFor, fakeDevice, driveDevice, importBeforeStoreOpens };
