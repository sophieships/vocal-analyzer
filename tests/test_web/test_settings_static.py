"""Behaviour coverage for the Settings surface (web/app/settings.ts).

The band math is node-tested via settings-logic.ts. These tests boot
settings.ts under jsdom with a stubbed application and drive the whisper
backend selector, the analysis defaults, the speaker references, the gender
switch, Save and a failed load, then read the resulting controls and status
line.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.xdist_group(name="settings_dom")

STATIC_DIR = Path("web/app")

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_GOLDEN_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
SETTINGS_JS = REPO_ROOT / "web/app/settings.ts"


# ── whisper-backend capability gating (real DOM via jsdom) ──────────────────

# Bundles settings.ts, the application bootstrap and gender-prefs.ts into a
# jsdom window with a stubbed application, activates the Settings surface, drains the async
# load(), and reports the whisper-backend <select> state (per-option disabled +
# text, the select's value, and the status line) for each named scenario.
_DOM_HARNESS = r"""
const { JSDOM } = require('jsdom');
const [settingsPath] = process.argv.slice(2);
const scenarios = JSON.parse(process.env.SCENARIOS_JSON);
const path = require('path');
const root = path.resolve(path.dirname(settingsPath), '../..');
const bootstrapPath = path.join(root, 'web/app/application/bootstrap.ts');
let bundle;

const profilesDoc = {
  profiles: [{
    key: 'feminine_reference',
    display_name: 'Feminine reference',
    target_bands: {
      pitch: { low: 165, high: 255 },
      resonance: { low: 1175, high: 1300 },
      expressiveness: { low: 3, high: 6 },
    },
  }, {
    key: 'masculine_reference',
    display_name: 'Masculine reference',
    target_bands: {
      pitch: { low: 90, high: 155 },
      resonance: { low: 990, high: 1100 },
      expressiveness: { low: 3, high: 6 },
    },
  }],
  default_profile: 'feminine_reference',
};
const prefsDoc = {
  target_overrides: {},
  display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'phrase' },
};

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
  let confirmAnswer = false;
  window.confirm = (message) => { out.confirms.push(message); return confirmAnswer; };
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
  await settle();
  out.removedAfterDeclining = [...log.removedFiles];
  confirmAnswer = true;
  button(doc, 'Delete files').click();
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

// Enrolls "alto" through the form, then deletes the first listed reference,
// reading the list and the status line after each step.
async function driveReferences(window, log) {
  const doc = window.document;
  const names = () => Array.from(doc.querySelectorAll('#reference-list li'))
    .map((row) => row.querySelector('.set-label').textContent);
  const status = () => doc.getElementById('reference-status').textContent;
  const out = { listed: names(), listedStatus: status() };
  doc.querySelector('input[aria-label="Reference name"]').value = 'alto';
  const file = doc.querySelector('input[aria-label="Reference audio"]');
  Object.defineProperty(file, 'files', { configurable: true,
    value: [new window.File(['RIFF'], 'alto.wav', { type: 'audio/wav' })] });
  Array.from(doc.querySelectorAll('button')).find((b) => b.textContent === 'Enroll').click();
  await waitFor(() => status() === 'Reference enrolled.');
  out.enrolled = { names: names(), status: status() };
  doc.querySelector('#reference-list li button').click();
  await waitFor(() => status() === 'Reference deleted.');
  out.deleted = { names: names(), status: status() };
  out.calls = log.referenceCalls;
  return out;
}

// Applies a preferences patch the way the server does: display merges per field, and target
// overrides per metric with null clearing one; other sections are replaced.
function mergePreferences(stored, patch) {
  const { display, target_overrides: overrides, ...rest } = patch;
  Object.assign(stored, rest);
  if (display) stored.display = { ...stored.display, ...display };
  if (overrides) {
    const next = { ...stored.target_overrides };
    for (const [metric, band] of Object.entries(overrides)) {
      if (band === null) delete next[metric];
      else next[metric] = band;
    }
    stored.target_overrides = next;
  }
}

const shownChoice = (doc, a, b) => doc
  .querySelector(`button.on[data-value="${a}"], button.on[data-value="${b}"]`)
  .getAttribute('data-value');
const shownDisplay = (doc) => ({
  resonance_unit: shownChoice(doc, 'vtl_cm', 'dispersion_hz'),
  default_timeline_zoom: shownChoice(doc, 'full', 'phrase'),
});
const bandInputs = (doc) => Object.fromEntries(Array.from(doc.querySelectorAll('input.num'))
  .map((input) => [input.getAttribute('aria-label'), input.value]));

async function render(scenario) {
  const dom = new JSDOM(
    '<!doctype html><html><body><div id="settings-view"></div></body></html>',
    { url: 'http://localhost/#home', runScripts: 'dangerously', pretendToBeVisual: true },
  );
  const { window } = dom;
  const configDoc = {
    goal_profile: 'feminine_reference',
    goal_profile_chosen: scenario.goal_profile_chosen !== false,
    show_classification: true,
    whisper_model: 'small',
    whisper_backend: scenario.whisper_backend,
    supported_models: ['small'],
    supported_backends: ['auto', 'faster-whisper', 'mlx'],
    capabilities: scenario.capabilities,
    ...(scenario.analysis_settings ? { analysis_settings: scenario.analysis_settings } : {}),
  };
  const localPrefs = JSON.parse(JSON.stringify(prefsDoc));
  if (scenario.target_overrides) localPrefs.target_overrides = scenario.target_overrides;
  localPrefs.surface_display = {studio: {gender_coding: 'off'}};
  const globalCalls = [];
  let notifications = 0;
  window.structuredClone = structuredClone;
  window.eval(bundle);
  const configUpdates = [];
  let configReads = 0;
  const deviceLog = {
    usageRequests: [], removedPackages: [], removedFiles: [], imported: [], preferenceReads: 0,
    preferencePatches: [], referenceCalls: [],
  };
  let references = (scenario.references || []).map((name) => ({ name }));
  window.fixture.installApplication({
    getConfig: async () => {
      configReads++;
      if (configReads === 1) return configDoc;
      if (scenario.reconcile === 'fail') throw new Error('config read failed');
      if (scenario.reconcile === 'server_off') return {...configDoc, show_classification: false};
      return configDoc;
    },
    updateConfig: async (update) => {
      configUpdates.push(update);
      // The browser application refuses the native Whisper fields.
      const whisper = 'whisper_model' in update || 'whisper_backend' in update;
      if (scenario.environment === 'browser' && whisper) {
        throw new Error('Native transcription settings is unavailable in this browser.');
      }
      if (scenario.fail_gender_write && 'show_classification' in update) {
        throw new Error('config write failed');
      }
      if ('goal_profile' in update) configDoc.goal_profile_chosen = true;
      return Object.assign(configDoc, update);
    },
    getProfiles: async () => profilesDoc,
    getCapabilities: async () => {
      if (scenario.fail_capabilities) throw new Error('capabilities failed');
      return {environment: scenario.environment || 'http'};
    },
    getPreferences: async () => {
      deviceLog.preferenceReads++;
      if (scenario.device && scenario.device.prefs_read_fails && deviceLog.imported.length) {
        throw new window.Error('preferences are locked');
      }
      return JSON.parse(JSON.stringify(localPrefs));
    },
    patchPreferences: async (body) => {
      deviceLog.preferencePatches.push(body);
      if (scenario.fail_prefs_patch && 'target_overrides' in body) {
        throw new Error('prefs patch rejected');
      }
      // Another tab saved after this page read the preferences, so this write is refused.
      if (scenario.newer_preferences && deviceLog.preferencePatches.length === 1) {
        mergePreferences(localPrefs, scenario.newer_preferences);
        throw new window.fixture.ApplicationError(
          'PREFERENCES_CONFLICT', 'Preferences changed in another tab.', 409);
      }
      mergePreferences(localPrefs, body);
      return JSON.parse(JSON.stringify(localPrefs));
    },
    authStatus: async () => ({required: false}),
    listReferences: async () => {
      deviceLog.referenceCalls.push(['list']);
      return { references };
    },
    createReference: async (name, file) => {
      deviceLog.referenceCalls.push(['create', name, file.name]);
      references = [...references, { name }];
      return { name };
    },
    deleteReference: async (name) => {
      deviceLog.referenceCalls.push(['delete', name]);
      references = references.filter((r) => r.name !== name);
    },
  });
  const setGlobal = window.fixture.genderPrefs.setGlobal;
  window.fixture.genderPrefs.setGlobal = (on) => { globalCalls.push(on); return setGlobal(on); };
  window.fixture.genderPrefs.subscribe(() => { notifications++; });
  let device = null;
  let openStore = null;
  if (scenario.device) {
    device = fakeDevice(window, scenario.device, deviceLog, () => {
      localPrefs.display = { ...localPrefs.display, resonance_unit: 'vtl_cm' };
      configDoc.show_classification = false;
    });
    device.packages.owner = device;
    if (scenario.device.opens_late) {
      const opening = new Promise((resolve) => { openStore = () => resolve(device); });
      window.fixture.installDevice(opening);
    } else {
      window.fixture.installDevice(device);
    }
  }
  window.fixture.settings.activate();
  for (let i = 0; i < 12; i++) await new Promise((r) => setImmediate(r));
  const select = window.document.querySelector('select[aria-label="Whisper backend"]');
  if (!select) throw new Error('whisper backend <select> not found');
  // Optional post-load interaction: pick a different backend through the real
  // change handler (the remediation flow the warning copy points the user at).
  if (scenario.select_backend) {
    select.value = scenario.select_backend;
    select.dispatchEvent(new window.Event('change', { bubbles: true }));
    for (let i = 0; i < 4; i++) await new Promise((r) => setImmediate(r));
  }
  const doc = window.document;
  const analysisControl = (label) => doc.querySelector(`[aria-label="${label}"]`);
  const initialPitchFloor = analysisControl('Pitch floor').value;
  for (const [label, value] of Object.entries(scenario.edit_analysis || {})) {
    analysisControl(label).value = value;
    analysisControl(label).dispatchEvent(new window.Event('change', { bubbles: true }));
    await settle(4);
  }
  const genderSwitch = window.document.querySelector('[role="switch"]');
  if (scenario.toggle_gender) {
    genderSwitch.click();
    for (let i = 0; i < 12; i++) await new Promise((r) => setImmediate(r));
  }
  const statusEl = window.document.querySelector('p.text-xs.text-fog2');
  const saveBtn = Array.from(window.document.querySelectorAll('button'))
    .find((b) => b.textContent === 'Save changes');
  if (!saveBtn) throw new Error('Save changes button not found');
  if (scenario.confirm_profile) {
    Array.from(doc.querySelectorAll('button'))
      .find(b => b.textContent === 'Use this profile').click();
  }
  if (scenario.reset) {
    Array.from(window.document.querySelectorAll('button'))
      .find(b => b.textContent === 'Reset to defaults').click();
    for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r));
  }
  if (scenario.edit_preferences) {
    doc.querySelector('button[data-value="full"]').click();
    const pitchLow = doc.querySelector('input[aria-label="Speaking pitch (median F0) low"]');
    pitchLow.value = '150';
    pitchLow.dispatchEvent(new window.Event('change', { bubbles: true }));
    await settle(4);
  }
  if (scenario.save || scenario.reset) {
    saveBtn.click();
    for (let i = 0; i < 16; i++) await new Promise(r => setImmediate(r));
  }
  let afterFirstSave = null;
  if (scenario.save_again) {
    afterFirstSave = {
      status: statusEl.textContent,
      saveDisabled: saveBtn.disabled,
      display: shownDisplay(doc),
      bandInputs: bandInputs(doc),
    };
    saveBtn.click();
    await settle(16);
  }
  const deviceResult = !device ? null
    : openStore ? await importBeforeStoreOpens(window, openStore, deviceLog)
    : await driveDevice(window, scenario, device, deviceLog);
  const referenceResult = scenario.drive_references
    ? await driveReferences(window, deviceLog) : null;
  const pitchError = analysisControl('Pitch floor').closest('.set-row')
    .querySelector('div.text-xs');
  return {
    initialPitchFloor,
    goalProfileChosen: configDoc.goal_profile_chosen,
    analysis: Object.fromEntries(
      ['Pitch floor', 'Pitch ceiling', 'Formant mode', 'Sibilant analysis']
        .map((label) => [label, analysisControl(label).value])),
    pitchError: pitchError.hidden ? null : pitchError.textContent,
    sibilantOptions: Array.from(analysisControl('Sibilant analysis').options).map((o) => o.value),
    device: deviceResult,
    references: referenceResult,
    deviceLog,
    browserSectionsHidden: Array.from(window.document.querySelectorAll("[data-browser-settings]"))
      .every(node => node.hidden),
    nativeSectionsHidden: Array.from(window.document.querySelectorAll("[data-native-settings]"))
      .every(node => node.hidden),
    globalCalls,
    configUpdates,
    genderChecked: genderSwitch.getAttribute('aria-checked'),
    notifications,
    surfaceDisplay: localPrefs.surface_display,
    storedPreferences: localPrefs,
    afterFirstSave,
    value: select.value,
    status: statusEl ? statusEl.textContent : null,
    saveDisabled: saveBtn.disabled,
    bandLabels: Array.from(window.document.querySelectorAll('.set-label'))
      .map((node) => node.textContent),
    bandInputs: bandInputs(window.document),
    options: Array.from(select.options).map((o) => ({
      value: o.value, disabled: o.disabled, selected: o.selected, text: o.textContent,
    })),
  };
}

(async () => {
  const {pathToFileURL} = require('url');
  const moduleEntry = path.join(root, 'tests/web_golden/module-entry.mjs');
  const {bundleModule} = await import(pathToFileURL(moduleEntry).href);
  bundle = (await bundleModule({contents: `
    export {settings} from ${JSON.stringify(settingsPath)};
    export {installApplication, installDevice} from ${JSON.stringify(bootstrapPath)};
    export {prefs} from ${JSON.stringify(path.join(root, 'web/app/prefs.ts'))};
    export {PackageInUseError}
      from ${JSON.stringify(path.join(root, 'web/app/packages/installer.ts'))};
    export {genderPrefs} from ${JSON.stringify(path.join(root, 'web/app/gender-prefs.ts'))};
    export {ApplicationError}
      from ${JSON.stringify(path.join(root, 'web/app/application/contracts.ts'))};
  `}, 'fixture')).toString();
  const out = {};
  for (const name of Object.keys(scenarios)) out[name] = await render(scenarios[name]);
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { process.stderr.write((e && e.stack) || String(e)); process.exit(1); });
"""

_TRANSCRIPTION_MLX_MISSING = {"transcription": {"faster_whisper": True, "mlx": False}}
_TRANSCRIPTION_NONE = {"transcription": {"faster_whisper": False, "mlx": False}}

_SAVED_ANALYSIS = {
    "pitch_floor": 90.0,
    "pitch_ceiling": 450.0,
    "formant_mode": "whole",
    "sibilant_method": "off",
}

_DOM_SCENARIOS = {
    # Saved overrides written by another client: one sets a single bound, one is inverted.
    "partial_band_overrides": {
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "target_overrides": {"pitch": {"low": 170}, "resonance": {"low": 1400, "high": 1200}},
    },
    "browser": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
    },
    # Browser build with its storage operations: every storage, backup and
    # package control is clicked; the browser grants persistent storage.
    "browser_device": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True},
    },
    # The same, with an unsaved Settings edit (full timeline zoom) when the backup is imported.
    "browser_device_import_dirty": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "edit_before_import": True},
    },
    # The same, with a backup chosen while this browser's storage is still opening.
    "browser_device_opens_late": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "opens_late": True},
    },
    # The same, with a file that is not a backup.
    "browser_device_import_fails": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "import_fails": True},
    },
    # The same, where the preferences cannot be read after the import.
    "browser_device_prefs_unreadable": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "prefs_read_fails": True},
    },
    # The same, but the browser refuses persistent storage.
    "browser_device_denied": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": False},
    },
    "save_gender": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "mlx",
        "select_backend": "auto",
        "save": True,
    },
    "reset_gender": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "mlx",
        "reset": True,
    },
    # mlx not installed, but the saved backend (auto) still resolves.
    "mlx_missing_saved_auto": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
    },
    # the saved backend itself is the unavailable one — the guard case.
    "saved_mlx_unavailable": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "mlx",
    },
    # neither transcription backend installed — even "auto" is unavailable.
    "no_backends_saved_auto": {
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
    },
    # nothing installed with a CONCRETE saved backend — the same
    # nothing-installed copy must show ("pick another" would point at an
    # all-disabled list).
    "no_backends_saved_mlx": {
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "mlx",
    },
    # gender switch flipped while another edit is pending.
    "toggle_gender_with_pending_edit": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "select_backend": "faster-whisper",
        "toggle_gender": True,
    },
    "toggle_gender_clean": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "toggle_gender": True,
    },
    # the gender write fails and a concurrent Save already stored "off".
    "toggle_gender_write_fails_server_off": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "toggle_gender": True,
        "fail_gender_write": True,
        "reconcile": "server_off",
    },
    # the gender write fails and the reconciling GET /config fails too.
    "toggle_gender_write_and_reconcile_fail": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "toggle_gender": True,
        "fail_gender_write": True,
        "reconcile": "fail",
    },
    "save_with_prefs_patch_rejected": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "select_backend": "faster-whisper",
        "edit_preferences": True,
        "fail_prefs_patch": True,
        "save": True,
    },
    # The user changes the timeline zoom and the pitch band, and another tab saves a VTL unit
    # and an expressiveness band before this tab's Save, which the store refuses; then Save again.
    "preferences_conflict": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "edit_preferences": True,
        "newer_preferences": {
            "display": {"resonance_unit": "vtl_cm"},
            "target_overrides": {"expressiveness": {"low": 2, "high": 7}},
        },
        "save": True,
        "save_again": True,
    },
    # Analysis defaults saved by an earlier Save or by the CLI.
    "analysis_saved": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "analysis_settings": _SAVED_ANALYSIS,
    },
    "analysis_edited_and_saved": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "analysis_settings": _SAVED_ANALYSIS,
        "edit_analysis": {
            "Pitch floor": "60",
            "Pitch ceiling": "800",
            "Formant mode": "both",
            "Sibilant analysis": "word_gated",
        },
        "save": True,
    },
    "analysis_pitch_inverted": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "edit_analysis": {"Pitch floor": "500", "Pitch ceiling": "400"},
        "save": True,
    },
    "analysis_reset": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "analysis_settings": _SAVED_ANALYSIS,
        "reset": True,
    },
    "unchosen_analysis_edited_and_saved": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "goal_profile_chosen": False,
        "edit_analysis": {"Pitch floor": "65"},
        "save": True,
    },
    "unchosen_profile_changed_and_saved": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "goal_profile_chosen": False,
        "edit_analysis": {"Base profile": "masculine_reference"},
        "save": True,
    },
    "unchosen_profile_confirmed_and_saved": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "goal_profile_chosen": False,
        "confirm_profile": True,
        "save": True,
    },
    "browser_analysis_edited_and_saved": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "edit_analysis": {"Pitch floor": "90"},
        "save": True,
    },
    # The installed app lists one enrolled reference; the user enrolls another
    # and deletes the first.
    "references": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "references": ["voice"],
        "drive_references": True,
    },
    "load_fails": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "auto",
        "fail_capabilities": True,
    },
    # an old server that omits the capabilities field entirely.
    "old_server_no_capabilities": {
        "capabilities": None,
        "whisper_backend": "mlx",
    },
    # the remediation flow: saved backend unavailable, then the user picks an
    # available one through the real change handler.
    "remediate_pick_available": {
        "capabilities": _TRANSCRIPTION_MLX_MISSING,
        "whisper_backend": "mlx",
        "select_backend": "auto",
    },
}


def _require_dom_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors test_home_practice_dom.py: locally the test skips cleanly when the
    contributor has not run ``make web-golden-install``; CI sets
    ``VOCAL_REQUIRE_GOLDEN=1`` so a missing runtime fails instead of silently
    passing.
    """
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install node and "
                "run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the Settings capability DOM test")
    if not (WEB_GOLDEN_NODE_MODULES / "jsdom").exists():
        _skip_or_fail(
            "tests/web_golden/node_modules/jsdom is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


@pytest.fixture(scope="module")
def backend_selector(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict]:
    """Render every capability scenario in one node process, keyed by name."""
    _require_dom_runtime()
    harness = tmp_path_factory.mktemp("settings_dom") / "harness.cjs"
    harness.write_text(_DOM_HARNESS, encoding="utf-8")
    env = dict(os.environ)
    env["NODE_PATH"] = str(WEB_GOLDEN_NODE_MODULES)
    env["SCENARIOS_JSON"] = json.dumps(_DOM_SCENARIOS)
    result = subprocess.run(
        ["node", str(harness), str(SETTINGS_JS)],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, (
        f"settings DOM harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    return json.loads(result.stdout)


def _option(rendered: dict, value: str) -> dict:
    for opt in rendered["options"]:
        if opt["value"] == value:
            return opt
    raise AssertionError(f"no backend option with value {value!r} in {rendered['options']}")


def test_unavailable_backend_option_is_disabled_and_annotated(
    backend_selector: dict[str, dict],
) -> None:
    """A false transcription capability disables its <option> and appends the
    'not installed' annotation to the option label (via textContent — options
    hold only text). The installed backends stay enabled and un-annotated."""
    rendered = backend_selector["mlx_missing_saved_auto"]
    mlx = _option(rendered, "mlx")
    assert mlx["disabled"] is True, "mlx option should be disabled when not installed"
    assert "not installed" in mlx["text"], "the missing annotation should be appended"
    assert "MLX (Apple Silicon)" in mlx["text"], "the human label is kept alongside the annotation"

    for value in ("auto", "faster-whisper"):
        opt = _option(rendered, value)
        assert opt["disabled"] is False, f"{value} is installed and must stay enabled"
        assert "not installed" not in opt["text"], f"{value} must not be annotated"
    # The saved backend (auto) is available here, so no warning is surfaced.
    assert rendered["status"] == "No unsaved changes."


def test_settings_renders_profile_backed_expressiveness_editor(
    backend_selector: dict[str, dict],
) -> None:
    rendered = backend_selector["old_server_no_capabilities"]

    assert "Expressiveness (pitch variation)" in rendered["bandLabels"]


def test_settings_edits_the_band_practice_scores_against(
    backend_selector: dict[str, dict],
) -> None:
    """A saved bound replaces the profile's on its own, and an inverted override
    is ignored, the same as the targets Practice and Home resolve."""
    inputs = backend_selector["partial_band_overrides"]["bandInputs"]
    pitch = [value for label, value in inputs.items() if label.startswith("Speaking pitch")]
    resonance = [value for label, value in inputs.items() if label.startswith("Resonance")]

    assert pitch == ["170", "255"]
    assert resonance == ["1175", "1300"]


def test_auto_disabled_only_when_no_backend_installed(
    backend_selector: dict[str, dict],
) -> None:
    """'auto' resolves to whichever transcription backend is present, so it is
    disabled only when every backend is explicitly reported missing. With
    everything disabled, the warning must not say "pick another" — there is
    nothing to pick — regardless of whether the saved backend is auto or a
    concrete one."""
    nothing_installed = (
        "No Whisper backend is installed on this machine — transcription is unavailable."
    )
    rendered = backend_selector["no_backends_saved_auto"]
    for value in ("auto", "faster-whisper", "mlx"):
        assert _option(rendered, value)["disabled"] is True, f"{value} should be disabled"
    assert rendered["status"] == nothing_installed, (
        "the nothing-installed case gets its own copy (auto is a resolver, not a package)"
    )
    # Same copy when the saved backend is concrete: "install it or pick
    # another" would point at an all-disabled list.
    concrete = backend_selector["no_backends_saved_mlx"]
    assert concrete["value"] == "mlx", "the concrete saved backend is still not rewritten"
    assert concrete["status"] == nothing_installed, (
        "a concrete saved backend with nothing installed gets the nothing-installed copy too"
    )


def test_persisted_unavailable_backend_warns_without_rewriting(
    backend_selector: dict[str, dict],
) -> None:
    """A saved backend that is no longer installed must be surfaced (disabled
    option + a warning) but NEVER silently rewritten: the select keeps the saved
    value selected so a later Save can't clobber the user's choice."""
    rendered = backend_selector["saved_mlx_unavailable"]
    assert rendered["value"] == "mlx", "the saved backend must not be rewritten"
    mlx = _option(rendered, "mlx")
    assert mlx["disabled"] is True and mlx["selected"] is True, (
        "the unavailable saved backend stays selected even while disabled"
    )
    assert rendered["status"] is not None and "isn't installed" in rendered["status"], (
        "the persisted-unavailable case must surface a warning"
    )
    # Nothing was edited, so Save stays gated off — the warned state alone
    # cannot trigger a write of the (still-unchanged) saved value.
    assert rendered["saveDisabled"] is True


def test_absent_capabilities_leaves_every_backend_enabled(
    backend_selector: dict[str, dict],
) -> None:
    """An old server that omits the capabilities field must not brick the
    selector: every backend stays enabled and no warning is raised, even for a
    saved backend that a newer server might have flagged."""
    rendered = backend_selector["old_server_no_capabilities"]
    for value in ("auto", "faster-whisper", "mlx"):
        opt = _option(rendered, value)
        assert opt["disabled"] is False, f"{value} must stay enabled without a capabilities report"
        assert "not installed" not in opt["text"]
    assert rendered["value"] == "mlx"
    assert rendered["status"] == "No unsaved changes."


def test_picking_an_available_backend_clears_the_warning_and_enables_save(
    backend_selector: dict[str, dict],
) -> None:
    """The recovery flow the warning copy points at ("pick another") must work:
    starting from a persisted-unavailable backend, selecting an available one
    through the real change handler swaps the warning for the dirty prompt and
    enables Save. (After the pick, the live selection is available, so the
    warning branch is false on its own — this does not pin syncControls'
    else-if ordering for a state where both are true.) Guards a refactor that
    keys the warning off the loaded (not live) selection, or drops the status
    re-sync on change — every existing test only observes the post-load
    snapshot and would miss both."""
    rendered = backend_selector["remediate_pick_available"]
    assert rendered["value"] == "auto", "the change handler should move the live selection"
    assert rendered["status"] == "Unsaved changes — press Save to apply.", (
        "picking an available backend replaces the capability warning with the dirty prompt"
    )
    assert "isn't installed" not in (rendered["status"] or ""), "the warning must clear"
    assert rendered["saveDisabled"] is False, "the edit must be savable"
    # The unavailable option stays disabled+annotated for context; only the
    # selection moved.
    mlx = _option(rendered, "mlx")
    assert mlx["disabled"] is True and "not installed" in mlx["text"]


def test_save_and_reset_clear_gender_overrides_via_resolver(backend_selector):
    for name, expected_calls in (("save_gender", [True]), ("reset_gender", [True, True])):
        rendered = backend_selector[name]
        assert rendered["globalCalls"] == expected_calls
        assert rendered["notifications"] >= len(expected_calls)
        assert all(
            prefs["gender_coding"] == "inherit"
            for prefs in rendered["surfaceDisplay"].values()
        )


def test_browser_settings_hides_native_controls(backend_selector: dict[str, dict]) -> None:
    assert backend_selector["browser"]["nativeSectionsHidden"] is True
    assert backend_selector["mlx_missing_saved_auto"]["nativeSectionsHidden"] is False
    assert backend_selector["browser"]["status"] == "No unsaved changes."


def test_settings_enrolls_and_deletes_speaker_references(
    backend_selector: dict[str, dict],
) -> None:
    rendered = backend_selector["references"]["references"]
    assert rendered["listed"] == ["voice"]
    assert rendered["enrolled"] == {"names": ["voice", "alto"], "status": "Reference enrolled."}
    assert rendered["deleted"] == {"names": ["alto"], "status": "Reference deleted."}
    assert rendered["calls"] == [
        ["list"],
        ["create", "alto", "alto.wav"],
        ["list"],
        ["delete", "voice"],
        ["list"],
    ]


def test_browser_settings_does_not_ask_for_speaker_references(
    backend_selector: dict[str, dict],
) -> None:
    assert backend_selector["browser"]["deviceLog"]["referenceCalls"] == []


def test_native_settings_hides_browser_storage_controls(backend_selector: dict[str, dict]) -> None:
    assert backend_selector["mlx_missing_saved_auto"]["browserSectionsHidden"] is True
    assert backend_selector["browser_device"]["browserSectionsHidden"] is False
    assert backend_selector["browser_device"]["nativeSectionsHidden"] is True


def test_browser_settings_reports_storage_use_and_the_persistence_answer(
    backend_selector: dict[str, dict],
) -> None:
    granted = backend_selector["browser_device"]
    initial = granted["device"]["initial"]
    assert initial["usage"] == "Using 42 MB of the 1.2 GB this browser allows for this site."
    assert "not persistent yet" in initial["persistence"]
    assert "will not delete your recordings" in granted["device"]["persistence"]
    assert granted["device"]["persistButtonHidden"] is True
    assert granted["deviceLog"]["usageRequests"][:2] == [False, True]
    denied = backend_selector["browser_device_denied"]["device"]
    assert "did not grant persistent storage" in denied["persistence"]
    assert denied["persistButtonHidden"] is False


def test_browser_settings_exports_and_imports_backups(backend_selector: dict[str, dict]) -> None:
    rendered = backend_selector["browser_device"]
    downloads = rendered["device"]["exportDownloads"]
    assert len(downloads) == 1 and downloads[0].startswith("vocal-analyzer-backup-")
    assert downloads[0].endswith(".vab")
    assert rendered["device"]["exportStatus"].startswith("Backup downloaded (12 bytes).")
    assert rendered["deviceLog"]["imported"] == ["old-phone.vab"]
    assert rendered["device"]["importStatus"].startswith(
        "Imported 2 recordings. Skipped 1 recording already on this device or deleted here"
    )


def test_browser_settings_imports_a_backup_chosen_before_storage_opens(
    backend_selector: dict[str, dict],
) -> None:
    """A backup chosen while storage is still opening is imported once it opens (#642)."""
    rendered = backend_selector["browser_device_opens_late"]["device"]
    assert rendered["beforeOpen"] == {"status": "Importing old-phone.vab…", "imported": []}
    assert rendered["afterOpen"]["imported"] == ["old-phone.vab"]
    assert rendered["afterOpen"]["status"].startswith("Imported 2 recordings.")


def test_browser_settings_shows_why_an_import_failed(backend_selector: dict[str, dict]) -> None:
    failed = backend_selector["browser_device_import_fails"]
    assert failed["device"]["importStatus"] == "Import failed: the file is not a backup"
    assert failed["deviceLog"]["imported"] == []
    unreadable = backend_selector["browser_device_prefs_unreadable"]["device"]["importStatus"]
    assert unreadable.startswith("Imported 2 recordings.")
    assert unreadable.endswith(
        "The imported preferences could not be read (preferences are locked); "
        "reload the page to apply them."
    )


def test_browser_settings_applies_imported_preferences_without_a_page_reload(
    backend_selector: dict[str, dict],
) -> None:
    """The backup import wrote a VTL resonance unit to storage. Settings reads preferences
    again through the shared store, so every surface and the Settings form show it."""
    rendered = backend_selector["browser_device"]
    after_import = rendered["device"]["afterImport"]
    assert after_import["preferenceReads"] == 1
    assert after_import["sharedResonanceUnit"] == "vtl_cm"
    assert after_import["shownResonanceUnit"] == "vtl_cm"
    assert "Unsaved Settings changes" not in rendered["device"]["importStatus"]


def test_browser_settings_applies_imported_gender_coding_without_a_page_reload(
    backend_selector: dict[str, dict],
) -> None:
    """The backup import turned gender coding off in the stored config. The shared
    gender-coding resolver, which other surfaces read, and the Settings switch follow it."""
    after_import = backend_selector["browser_device"]["device"]["afterImport"]
    assert after_import["sharedGenderDefault"] is False
    assert after_import["genderSwitch"] == "false"


def test_browser_settings_import_replaces_unsaved_edits_and_says_so(
    backend_selector: dict[str, dict],
) -> None:
    """An unsaved edit (full timeline zoom) is replaced by the preferences after the import,
    the import status says so, and a Save afterwards does not write the old edit back."""
    rendered = backend_selector["browser_device_import_dirty"]
    after_import = rendered["device"]["afterImport"]
    assert after_import["shownResonanceUnit"] == "vtl_cm"
    assert after_import["shownTimelineZoom"] == "phrase"
    assert rendered["device"]["importStatus"].endswith(
        "Unsaved Settings changes were replaced by the preferences on this device after the import."
    )
    assert all(
        patch.get("display", {}).get("default_timeline_zoom") != "full"
        for patch in after_import["patchesFromSave"]
    )
    assert rendered["saveDisabled"] is True


def test_browser_settings_lists_packages_with_size_links_and_removal(
    backend_selector: dict[str, dict],
) -> None:
    device = backend_selector["browser_device"]["device"]
    initial = device["initial"]
    assert initial["packageTitles"] == ["Analysis runtime", "Model package speaker (version 2)"]
    assert initial["packageStatus"][0] == (
        "Installed · 11 MB download · 25 MB of files on this device"
    )
    assert initial["runtimeHelp"].endswith(
        "Removing the analysis runtime frees 25 MB. "
        "It downloads again the next time you analyze a recording."
    )
    assert "frees 26 MB" in initial["modelHelp"]
    assert initial["runtimeLinks"] == [
        ["Source code and licenses", "http://localhost/sources.html"],
        ["Notices", "http://localhost/runtime/NOTICES.md"],
    ]
    # Removal while an analysis or live recording holds the runtime says what is using it.
    assert device["inUseStatus"] == (
        "This package is in use by an analysis, a live recording or a download in this tab "
        "or another Vocal Analyzer tab. Remove it after that finishes."
    )
    assert "It is not downloaded yet" in device["afterRemoval"]["runtimeHelp"]
    assert device["afterRemoval"]["runtimeInstallVisible"] is True
    # This release publishes no model packages, so an installed one can only be removed.
    assert device["modelButtons"] == ["Remove package"]
    assert device["modelEntryPresent"] is False
    assert backend_selector["browser_device"]["deviceLog"]["removedPackages"] == [
        "runtime-1",
        "runtime-1",
        "speaker@2",
    ]


def test_browser_settings_downloads_unindexed_files_and_deletes_only_after_confirmation(
    backend_selector: dict[str, dict],
) -> None:
    rendered = backend_selector["browser_device"]
    device = rendered["device"]
    assert device["initial"]["unindexedHidden"] is False
    assert device["initial"]["unindexedText"].startswith("2 stored files have no entry")
    assert device["unindexedDownloads"] == [
        "vocal-analyzer-file-file-a.wav",
        "vocal-analyzer-file-file-b.ogg",
    ]
    assert device["unindexedStatus"] == "Downloaded 2 files."
    assert device["confirms"][0].startswith("Delete 2 stored files permanently?")
    assert device["removedAfterDeclining"] == []
    assert rendered["deviceLog"]["removedFiles"] == ["file-a", "file-b"]
    assert device["unindexedHiddenAfterDelete"] is True


def test_gender_switch_persists_on_click_and_keeps_other_edits_pending(
    backend_selector: dict[str, dict],
) -> None:
    """Flipping the switch writes show_classification at once; a pending
    edit elsewhere on the form stays unsaved and Save stays enabled."""
    rendered = backend_selector["toggle_gender_with_pending_edit"]
    assert rendered["globalCalls"] == [False]
    assert {"show_classification": False} in rendered["configUpdates"]
    assert rendered["genderChecked"] == "false"
    assert rendered["status"] == (
        "Gender coding off everywhere — saved. Other changes still need Save."
    )
    assert rendered["saveDisabled"] is False


def test_gender_switch_alone_leaves_the_form_clean(backend_selector: dict[str, dict]) -> None:
    rendered = backend_selector["toggle_gender_clean"]
    assert rendered["status"] == "Gender coding off everywhere — saved."
    assert rendered["saveDisabled"] is True


def test_failed_gender_write_shows_the_server_value(backend_selector: dict[str, dict]) -> None:
    """A failed write reconciles against GET /config rather than reverting
    blindly, and falls back to the pre-toggle value when that GET fails."""
    message = "Couldn't save gender coding — the switch shows the saved value."
    server_off = backend_selector["toggle_gender_write_fails_server_off"]
    assert server_off["genderChecked"] == "false"
    assert server_off["status"] == message
    assert server_off["saveDisabled"] is True
    both_fail = backend_selector["toggle_gender_write_and_reconcile_fail"]
    assert both_fail["genderChecked"] == "true"
    assert both_fail["status"] == message
    assert both_fail["saveDisabled"] is True


def test_save_writes_config_even_when_the_prefs_patch_fails(
    backend_selector: dict[str, dict],
) -> None:
    rendered = backend_selector["save_with_prefs_patch_rejected"]
    assert any(
        update.get("whisper_backend") == "faster-whisper"
        for update in rendered["configUpdates"]
    ), "the config PUT must still run after the preferences PATCH is rejected"
    assert rendered["status"] == (
        "Saved your profile, analysis defaults and transcription, "
        "but not your targets/display — try Save again."
    )
    assert rendered["saveDisabled"] is False, "the unsaved preferences half stays retryable"


def test_save_after_another_tab_saved_keeps_edits_and_takes_the_newer_values(
    backend_selector: dict[str, dict],
) -> None:
    """The refused Save shows why, keeps the user's zoom and pitch edits, and shows the other
    tab's unit and expressiveness band; the next Save sends only the user's edits."""
    rendered = backend_selector["preferences_conflict"]
    refused = rendered["afterFirstSave"]
    assert refused["status"] == (
        "Preferences changed in another tab. Your edits are kept; press Save to apply them."
    )
    assert refused["saveDisabled"] is False
    assert refused["display"] == {"resonance_unit": "vtl_cm", "default_timeline_zoom": "full"}
    assert refused["bandInputs"]["Speaking pitch (median F0) low"] == "150"
    assert refused["bandInputs"]["Expressiveness (pitch variation) low"] == "2"
    assert refused["bandInputs"]["Expressiveness (pitch variation) high"] == "7"

    # Each Save also resets per-surface gender coding through its own patch.
    form_patches = [
        patch
        for patch in rendered["deviceLog"]["preferencePatches"]
        if "display" in patch or "target_overrides" in patch
    ]
    assert len(form_patches) == 2
    assert form_patches[-1] == {
        "target_overrides": {"pitch": {"low": 150, "high": 255}},
        "display": {"default_timeline_zoom": "full"},
    }
    stored = rendered["storedPreferences"]
    assert stored["display"] == {"resonance_unit": "vtl_cm", "default_timeline_zoom": "full"}
    assert stored["target_overrides"] == {
        "pitch": {"low": 150, "high": 255},
        "expressiveness": {"low": 2, "high": 7},
    }
    assert rendered["status"] == "No unsaved changes."


def test_failed_settings_load_shows_the_reload_prompt(backend_selector: dict[str, dict]) -> None:
    rendered = backend_selector["load_fails"]
    assert rendered["status"] == "Couldn't load your saved profile — reload to edit."
    assert rendered["saveDisabled"] is True


def test_settings_shows_the_saved_analysis_defaults(backend_selector: dict[str, dict]) -> None:
    rendered = backend_selector["analysis_saved"]
    assert rendered["analysis"] == {
        "Pitch floor": "90",
        "Pitch ceiling": "450",
        "Formant mode": "whole",
        "Sibilant analysis": "off",
    }
    assert rendered["status"] == "No unsaved changes."
    assert rendered["saveDisabled"] is True


def test_edited_analysis_defaults_save_to_config(backend_selector: dict[str, dict]) -> None:
    rendered = backend_selector["analysis_edited_and_saved"]
    assert rendered["configUpdates"][0] == {
        "pitch_floor": 60,
        "pitch_ceiling": 800,
        "formant_mode": "both",
        "sibilant_method": "word_gated",
        "whisper_model": "small",
        "whisper_backend": "auto",
    }
    assert rendered["status"] == "No unsaved changes."


def test_saving_an_analysis_default_does_not_name_the_goal_profile(
    backend_selector: dict[str, dict],
) -> None:
    """Naming goal_profile marks the goal as chosen, so an analysis-only save omits it."""
    rendered = backend_selector["unchosen_analysis_edited_and_saved"]
    update = rendered["configUpdates"][0]
    assert rendered["initialPitchFloor"] == "75"
    assert all("goal_profile" not in u for u in rendered["configUpdates"])
    assert update["pitch_floor"] == 65
    assert rendered["goalProfileChosen"] is False
    assert rendered["status"] == "No unsaved changes."


def test_saving_a_changed_profile_names_it(backend_selector: dict[str, dict]) -> None:
    rendered = backend_selector["unchosen_profile_changed_and_saved"]
    assert rendered["configUpdates"][0]["goal_profile"] == "masculine_reference"
    assert rendered["goalProfileChosen"] is True


def test_confirming_the_displayed_profile_names_it(backend_selector: dict[str, dict]) -> None:
    rendered = backend_selector["unchosen_profile_confirmed_and_saved"]
    assert rendered["configUpdates"][0]["goal_profile"] == "feminine_reference"
    assert rendered["goalProfileChosen"] is True
    assert rendered["status"] == "No unsaved changes."


def test_an_inverted_pitch_range_blocks_save(backend_selector: dict[str, dict]) -> None:
    rendered = backend_selector["analysis_pitch_inverted"]
    assert rendered["pitchError"] == "The pitch ceiling must be above the floor."
    assert rendered["status"] == "Fix the pitch range to save."
    assert rendered["saveDisabled"] is True
    assert rendered["configUpdates"] == []


def test_reset_restores_the_fresh_install_analysis_defaults(
    backend_selector: dict[str, dict],
) -> None:
    rendered = backend_selector["analysis_reset"]
    [update] = [u for u in rendered["configUpdates"] if "pitch_floor" in u]
    assert (
        update["pitch_floor"],
        update["pitch_ceiling"],
        update["formant_mode"],
        update["sibilant_method"],
    ) == (75, 600, "both", "energy")


def test_browser_saves_analysis_defaults_without_whisper_fields(
    backend_selector: dict[str, dict],
) -> None:
    rendered = backend_selector["browser_analysis_edited_and_saved"]
    assert rendered["configUpdates"][0] == {
        "pitch_floor": 90,
        "pitch_ceiling": 600,
        "formant_mode": "both",
        "sibilant_method": "energy",
    }
    assert rendered["status"] == "No unsaved changes."
    assert "word_gated" not in rendered["sibilantOptions"], "the browser build has no transcription"
    assert "word_gated" in backend_selector["analysis_saved"]["sibilantOptions"]


def test_word_gated_is_offered_only_with_a_transcription_backend(
    backend_selector: dict[str, dict],
) -> None:
    assert "word_gated" not in backend_selector["no_backends_saved_auto"]["sibilantOptions"]
    assert "word_gated" in backend_selector["mlx_missing_saved_auto"]["sibilantOptions"]
