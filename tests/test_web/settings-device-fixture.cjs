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
// The speaker package the release publishes; `spec.speaker_installed` installs it beforehand.
const SPEAKER_ID = 'wespeaker@3';

// Browser-only storage operations with in-memory state; `log` records what Settings asked for.
// `writeResonanceUnit(unit)` stands for the preferences a restore and its undo write to storage;
// it returns the unit it replaced.
function fakeDevice(window, spec, log, writeResonanceUnit) {
  let before = null;
  const installed = new Map([
    [
      RUNTIME_ID,
      {
        id: RUNTIME_ID,
        manifestUrl: '/packages/runtime-1/manifest.json',
        manifest: {
          schema_version: 1,
          runtime_id: RUNTIME_ID,
          pyodide: {
            files: [
              {
                path: 'pyodide.wasm',
                sha256: '',
                size_bytes: 10000000,
                uncompressed_size_bytes: 24000000,
              },
            ],
          },
          parselmouth: { path: 'parselmouth.whl', sha256: '', size_bytes: 1000000 },
          application: { path: 'app.whl', sha256: '', size_bytes: 300000 },
        },
      },
    ],
    [
      MODEL_ID,
      {
        id: MODEL_ID,
        manifestUrl: '/packages/speaker/manifest.json',
        manifest: {
          schema_version: 1,
          kind: 'model',
          package_id: 'speaker',
          version: '2',
          assets: [{ path: 'model.onnx', sha256: '', size_bytes: 26400000 }],
        },
      },
    ],
  ]);
  if (spec.speaker_installed)
    installed.set(SPEAKER_ID, {
      id: SPEAKER_ID,
      manifestUrl: '/models/abc/manifest.json',
      manifest: {
        schema_version: 1,
        kind: 'model',
        package_id: 'wespeaker',
        version: '3',
        assets: [
          { path: 'model.onnx', sha256: '', size_bytes: 26500000 },
          { path: 'ort.wasm', sha256: '', size_bytes: 12700000 },
        ],
      },
    });
  let unindexed = ['file-a', 'file-b'];
  const runtime = installed.get(RUNTIME_ID);
  const downloadWatchers = new Set();
  return {
    state: {
      runtimeInUse: true,
      // Installs the runtime as a download another surface started does, and reports it.
      finishRuntimeDownload() {
        installed.set(RUNTIME_ID, runtime);
        for (const watcher of downloadWatchers)
          watcher({ state: 'installed', id: RUNTIME_ID, receivedBytes: 1, totalBytes: 1 });
      },
    },
    release: {
      runtimeId: RUNTIME_ID,
      runtimeManifestUrl: 'http://localhost/runtime/manifest.json',
      runtimeManifestSha256: 'a'.repeat(64),
      noticesUrl: 'http://localhost/runtime/NOTICES.md',
      sourcesUrl: 'http://localhost/sources.html',
      speakerPackage: {
        packageId: SPEAKER_ID,
        manifestUrl: 'http://localhost/models/abc/manifest.json',
        manifestSha256: 'b'.repeat(64),
        downloadBytes: 39262493,
      },
    },
    speakerCapability: async () => ({
      state: installed.has(SPEAKER_ID) ? 'available' : 'uninstalled',
    }),
    removeSpeakerModel: async () => {
      log.removedSpeakerModels += 1;
      installed.delete(SPEAKER_ID);
    },
    watchRuntimeDownload: (watcher) => {
      downloadWatchers.add(watcher);
      return () => downloadWatchers.delete(watcher);
    },
    downloadRuntime: async () => {},
    packages: {
      status: async (id) => installed.get(id) || null,
      list: async () => [...installed.values()],
      install: async () => {
        throw new Error('install is not part of this scenario');
      },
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
      return {
        usage: 42000000,
        quota: 1200000000,
        persistence: request ? (spec.grant ? 'persistent' : 'denied') : 'best-effort',
      };
    },
    exportBackup: async () => new window.Blob(['backup bytes']),
    // Adds 2 recordings and 1 practice record, skips 1 recording, and replaces the display
    // choices and the pitch range; the undo keeps the pitch range, changed after the restore.
    restoreBackup: async (file, options = {}) => {
      if (spec.import_fails) throw new window.Error('the file is not a backup');
      if (!options.dryRun) {
        log.imported.push(file.name);
        before = writeResonanceUnit('vtl_cm');
      }
      return {
        dry_run: !!options.dryRun,
        backup_version: 4,
        added: { sessions: 2, unfinished_analyses: 0, practice_records: 1, speaker_references: 0 },
        skipped: {
          sessions: 1,
          unfinished_analyses: 0,
          practice_records: 0,
          speaker_references: 0,
        },
        replaced: ['preferences.display', 'settings.pitch_range'],
      };
    },
    undoRestore: async () => {
      log.undone.push(log.imported[log.imported.length - 1]);
      writeResonanceUnit(before);
      return {
        removed: { recordings: 2, practice_records: 1, speaker_references: 0 },
        kept: ['settings.pitch_range'],
      };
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
  const button = (root, text) =>
    Array.from(root.querySelectorAll('button')).find((b) => b.textContent === text && !b.hidden);
  const rowOf = (text) => button(doc, text).closest('.va-setting');
  const entry = (id) => doc.querySelector(`[data-package="${id}"]`);
  const help = (id) => entry(id) && entry(id).querySelector('p.va-caption').textContent;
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
  doc.addEventListener(
    'click',
    (event) => {
      const link = event.target;
      if (link.tagName !== 'A' || !link.download) return;
      out.downloads.push(link.download);
      event.preventDefault();
    },
    true
  );
  // Answers the open Confirm sheet, and records what it asked in `asked`.
  const answerSheet = (choice, asked = out.confirms) => {
    const sheet = doc.querySelector('dialog[open]');
    asked.push({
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
    usage: storageRow.querySelector('p.va-body').textContent,
    persistence: storageRow.querySelector('p[role=status]').textContent,
    packageTitles: Array.from(doc.querySelectorAll('[data-package] h2')).map((h) => h.textContent),
    packageStatus: Array.from(doc.querySelectorAll('[data-package] section p[role=status]')).map(
      (p) => p.textContent
    ),
    runtimeHelp: help(RUNTIME_ID),
    modelHelp: help(MODEL_ID),
    speakerHelp: help(SPEAKER_ID),
    speakerStatus:
      entry(SPEAKER_ID) && entry(SPEAKER_ID).querySelector('section p[role=status]').textContent,
    speakerButtons:
      entry(SPEAKER_ID) &&
      Array.from(entry(SPEAKER_ID).querySelectorAll('button'))
        .filter((b) => !b.hidden)
        .map((b) => b.textContent),
    unindexedHidden: rowOf('Delete files').hidden,
    unindexedText: rowOf('Delete files').querySelector('.va-caption').textContent,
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
  const choose = async () => {
    Object.defineProperty(input, 'files', {
      configurable: true,
      value: [new window.File(['vab'], 'old-phone.vab')],
    });
    input.dispatchEvent(new window.Event('change', { bubbles: true }));
    await settle(24);
  };
  const preferencesShown = (reads) => ({
    preferenceReads: log.preferenceReads - reads,
    sharedResonanceUnit: window.fixture.prefs.get().display.resonance_unit,
    shownResonanceUnit: doc.querySelector(
      '.va-seg[aria-label="Resonance unit"] [aria-pressed="true"]'
    ).textContent,
    shownTimelineZoom: doc.querySelector(
      '.va-seg[aria-label="Timeline opens at"] [aria-pressed="true"]'
    ).textContent,
  });
  out.restoreSheets = [];
  await choose();
  if (doc.querySelector('dialog[open]')) {
    out.statusUnderSheet = backupStatus.textContent;
    answerSheet('Cancel', out.restoreSheets);
    await settle();
    out.declinedStatus = backupStatus.textContent;
    out.restoredAfterDeclining = [...log.imported];
    await choose();
  }
  const readsBeforeRestore = log.preferenceReads;
  if (doc.querySelector('dialog[open]')) answerSheet('Restore', out.restoreSheets);
  await settle(24);
  out.importStatus = backupStatus.textContent;
  out.afterImport = preferencesShown(readsBeforeRestore);
  const bar = doc.querySelector('.va-undo');
  out.undoBar = bar && !bar.hidden ? bar.firstChild.textContent : null;
  if (out.undoBar) {
    const readsBeforeUndo = log.preferenceReads;
    button(bar, 'Undo').click();
    await settle(24);
    out.undoStatus = backupStatus.textContent;
    out.afterUndo = preferencesShown(readsBeforeUndo);
  }

  // The current runtime asks first; Keep it leaves it installed.
  const barText = () =>
    bar && !bar.hidden ? bar.querySelector('.va-undo__text').textContent : null;
  const pressUndo = () => {
    if (barText()) button(bar, 'Undo').click();
  };
  const runtimeStatus = () => entry(RUNTIME_ID).querySelector('section p[role=status]').textContent;
  out.runtimeSheets = [];
  const removeRuntime = async (choice) => {
    button(entry(RUNTIME_ID), 'Remove').click();
    await settle();
    if (doc.querySelector('dialog[open]')) answerSheet(choice, out.runtimeSheets);
    await settle(24);
  };
  await removeRuntime('Keep it');
  out.runtimeKept = { removed: [...log.removedPackages], status: runtimeStatus() };
  await removeRuntime('Remove the analyzer');
  out.inUseStatus = runtimeStatus();
  device.state.runtimeInUse = false;
  await removeRuntime('Remove the analyzer');
  out.afterRemoval = {
    runtimeHelp: help(RUNTIME_ID),
    runtimeInstallVisible: !!button(entry(RUNTIME_ID), 'Install'),
  };
  // A download that an analysis or the update at startup finishes shows in the open section.
  if (scenario.device.download_elsewhere) {
    device.state.finishRuntimeDownload();
    await settle(24);
    out.afterDownloadElsewhere = {
      status: runtimeStatus(),
      removeVisible: !!button(entry(RUNTIME_ID), 'Remove'),
    };
  }
  // An older package goes with the undo bar: Undo keeps it, and the bar ending removes it.
  const modelShown = () => ({
    undoBar: barText(),
    entryShown: !!entry(MODEL_ID) && !entry(MODEL_ID).hidden,
    removed: [...log.removedPackages],
  });
  out.modelButtons = Array.from(entry(MODEL_ID).querySelectorAll('button'))
    .filter((b) => !b.hidden)
    .map((b) => b.textContent);
  button(entry(MODEL_ID), 'Remove').click();
  await settle(24);
  out.modelPending = modelShown();
  pressUndo();
  await settle(24);
  out.modelUndone = modelShown();
  if (entry(MODEL_ID)) button(entry(MODEL_ID), 'Remove').click();
  await settle();
  window.dispatchEvent(new window.Event('pagehide'));
  await settle(24);
  out.modelEntryPresent = !!entry(MODEL_ID);
  if (entry(SPEAKER_ID) && button(entry(SPEAKER_ID), 'Remove')) {
    button(entry(SPEAKER_ID), 'Remove').click();
    await settle(24);
    // Null when Settings no longer lists the package.
    out.afterSpeakerRemoval = entry(SPEAKER_ID) && {
      help: help(SPEAKER_ID),
      status: entry(SPEAKER_ID).querySelector('section p[role=status]').textContent,
      buttons: Array.from(entry(SPEAKER_ID).querySelectorAll('button'))
        .filter((b) => !b.hidden)
        .map((b) => b.textContent),
    };
  }

  out.downloads = [];
  button(doc, 'Download files').click();
  await settle();
  out.unindexedDownloads = out.downloads;
  out.unindexedStatus = rowOf('Delete files').querySelector('p[role=status]').textContent;
  // Stray files go with the undo bar and no sheet.
  const strayShown = () => ({
    sheet: !!doc.querySelector('dialog[open]'),
    undoBar: barText(),
    rowHidden: rowOf('Delete files').hidden,
    removed: [...log.removedFiles],
  });
  button(doc, 'Delete files').click();
  await settle();
  out.strayPending = strayShown();
  if (out.strayPending.sheet) answerSheet('Keep it');
  pressUndo();
  await settle();
  out.strayUndone = strayShown();
  button(doc, 'Delete files').click();
  await settle();
  if (doc.querySelector('dialog[open]')) answerSheet('Delete 2 stored files');
  window.dispatchEvent(new window.Event('pagehide'));
  await settle();
  out.unindexedHiddenAfterDelete = Array.from(doc.querySelectorAll('.va-setting')).find((row) =>
    row.textContent.includes('Files without a database entry')
  ).hidden;
  return out;
}

// Chooses a backup while this browser's storage is still opening, lets it open, and restores it.
async function importBeforeStoreOpens(window, openStore, log) {
  const doc = window.document;
  const input = doc.querySelector('input[type=file][accept=".vab"]');
  const status = input.parentElement.querySelector('p[role=status]');
  Object.defineProperty(input, 'files', {
    configurable: true,
    value: [new window.File(['vab'], 'old-phone.vab')],
  });
  input.dispatchEvent(new window.Event('change', { bubbles: true }));
  await settle();
  const beforeOpen = { status: status.textContent, imported: [...log.imported] };
  openStore();
  await waitFor(() => doc.querySelector('dialog[open]'));
  Array.from(doc.querySelectorAll('dialog[open] button'))
    .find((b) => b.textContent === 'Restore')
    .click();
  await waitFor(() => status.textContent.startsWith('Restored'));
  return { beforeOpen, afterOpen: { status: status.textContent, imported: [...log.imported] } };
}

module.exports = { settle, waitFor, fakeDevice, driveDevice, importBeforeStoreOpens };
