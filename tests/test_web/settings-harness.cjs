// Bundles settings.ts, the application bootstrap and gender-prefs.ts into a
// jsdom window with a stubbed application, activates the Settings surface, drains the async
// load(), and reports the whisper-backend <select> state (per-option disabled +
// text, the select's value, and the status line) for each named scenario.
const { JSDOM } = require('jsdom');
const [settingsPath] = process.argv.slice(2);
const scenarios = JSON.parse(process.env.SCENARIOS_JSON);
const path = require('path');
const root = path.resolve(path.dirname(settingsPath), '../..');
const bootstrapPath = path.join(root, 'web/app/application/bootstrap.ts');
const { settle, fakeDevice, driveDevice, importBeforeStoreOpens } =
  require(path.join(root, 'tests/test_web/settings-device-fixture.cjs'));
const { prefsDoc, stubApplication, driveReferences, shownDisplay, bandInputs } =
  require(path.join(root, 'tests/test_web/settings-page-fixture.cjs'));
let bundle;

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
  const deviceLog = {
    usageRequests: [], removedPackages: [], removedFiles: [], imported: [], preferenceReads: 0,
    preferencePatches: [], referenceCalls: [],
  };
  window.fixture.installApplication(
    stubApplication(window, scenario, { configDoc, localPrefs, deviceLog, configUpdates }));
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
  if (scenario.edit_display) {
    doc.querySelector(`button[data-value="${scenario.edit_display}"]`).click();
    await settle(4);
  }
  let confirmDuringSave = null;
  if (scenario.save || scenario.reset) {
    saveBtn.click();
    // Edits made while the save's first request is still pending.
    for (const [label, value] of Object.entries(scenario.edit_during_save || {})) {
      analysisControl(label).value = value;
      analysisControl(label).dispatchEvent(new window.Event('change', { bubbles: true }));
    }
    if (scenario.confirm_during_save) {
      const confirm = Array.from(doc.querySelectorAll('button'))
        .find(b => b.textContent === 'Use this profile');
      confirmDuringSave = {disabled: confirm.disabled};
      confirm.click();
    }
    for (let i = 0; i < 16; i++) await new Promise(r => setImmediate(r));
  }
  let afterFirstSave = null;
  if (scenario.save_again) {
    afterFirstSave = {
      status: statusEl.textContent,
      saveDisabled: saveBtn.disabled,
      configUpdates: configUpdates.slice(),
      display: shownDisplay(doc),
      bandInputs: bandInputs(doc),
    };
    for (const [label, value] of Object.entries(scenario.edit_before_save_again || {})) {
      analysisControl(label).value = value;
      analysisControl(label).dispatchEvent(new window.Event('change', { bubbles: true }));
      await settle(4);
    }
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
    confirmDuringSave,
    goalProfile: configDoc.goal_profile,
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
    helpLinks: Array.from(window.document.querySelectorAll('a'))
      .filter(node => node.textContent === 'Open the user guide' && !node.closest('[hidden]'))
      .map(node => node.getAttribute('href')),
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
